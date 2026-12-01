"""Pure Graph IR & configuration diff engine for Flow Definitions.

Frappe-free: operates purely on parsed dicts (or JSON strings) so it can be
unit-tested without a database and safely reused after secret redaction.
"""

from __future__ import annotations

import json
from typing import Any

LAYOUT_KEYS = frozenset({"position", "ui", "layout", "viewport"})
IGNORED_TOP_KEYS = frozenset({"nodes", "entry", "fingerprint", "schema_version"}) | LAYOUT_KEYS
IGNORED_NODE_KEYS = frozenset({"id", "_sample"}) | LAYOUT_KEYS
MAX_VALUE_CHARS = 240
MAX_DIFF_ITEMS = 200


def _parse_graph(raw: dict | str | None) -> dict:
	if isinstance(raw, dict):
		return raw
	if isinstance(raw, str):
		try:
			parsed = json.loads(raw)
			return parsed if isinstance(parsed, dict) else {}
		except (json.JSONDecodeError, TypeError):
			return {}
	return {}


def _nodes_by_id(graph: dict) -> dict[str, dict]:
	nodes = graph.get("nodes")
	items: list[dict] = []
	if isinstance(nodes, dict):
		for key, val in nodes.items():
			if isinstance(val, dict):
				node = dict(val)
				node.setdefault("id", key)
				items.append(node)
	elif isinstance(nodes, list):
		items = [n for n in nodes if isinstance(n, dict) and n.get("id")]
	return {str(n["id"]): n for n in items}


def _node_label(node: dict) -> str:
	cfg = node.get("config")
	if isinstance(cfg, dict):
		for key in ("label", "title", "name"):
			if cfg.get(key):
				return str(cfg[key])
	return str(node.get("label") or node.get("name") or node.get("id") or "")


def _extract_edges(nodes: dict[str, dict]) -> set[tuple[str, str, str]]:
	"""Extract ``(from_id, pointer, to_id)`` edges matching ``huf.ai.graph.validator``."""
	edges: set[tuple[str, str, str]] = set()
	for nid, node in nodes.items():
		cfg = node.get("config") or {}
		if not isinstance(cfg, dict):
			cfg = {}
		ntype = node.get("type")
		targets: list[tuple[str, Any]] = [("next", node.get("next")), ("on_error", node.get("on_error"))]
		if ntype == "condition":
			targets.extend([
				("config.on_true", cfg.get("on_true")),
				("config.on_false", cfg.get("on_false")),
				("config.fallback_next", cfg.get("fallback_next")),
			])
		elif ntype in {"router.llm", "router.decision", "split"}:
			for i, opt in enumerate(cfg.get("options") or []):
				if isinstance(opt, dict):
					targets.append((f"config.options[{i}].node_id", opt.get("node_id")))
			targets.append(("config.default", cfg.get("default")))
		elif ntype == "human.approval":
			targets.extend([
				("config.approve_next", cfg.get("approve_next")),
				("config.reject_next", cfg.get("reject_next")),
				("config.timeout_next", cfg.get("timeout_next")),
			])
		elif ntype == "handoff":
			targets.append(("config.timeout_next", cfg.get("timeout_next")))
		elif ntype == "wait":
			resume = cfg.get("resume")
			if isinstance(resume, dict):
				targets.append(("config.resume.timeout_next", resume.get("timeout_next")))
		elif ntype == "foreach":
			for i, body_id in enumerate(cfg.get("body") or []):
				targets.append((f"config.body[{i}]", body_id))
		elif ntype == "parallel":
			for bi, branch in enumerate(cfg.get("branches") or []):
				if isinstance(branch, list):
					for ni, target_id in enumerate(branch):
						targets.append((f"config.branches[{bi}][{ni}]", target_id))
		for pointer, target in targets:
			if target is not None and target != "":
				edges.add((nid, pointer, str(target)))
	return edges


def _clip(value: Any) -> Any:
	if isinstance(value, str) and len(value) > MAX_VALUE_CHARS:
		return value[: MAX_VALUE_CHARS - 3] + "..."
	if isinstance(value, (dict, list)):
		text = json.dumps(value, sort_keys=True, default=str)
		if len(text) > MAX_VALUE_CHARS:
			return text[: MAX_VALUE_CHARS - 3] + "..."
	return value


def _diff_dicts(before: Any, after: Any, prefix: str = "") -> list[dict]:
	if before == after:
		return []
	if not isinstance(before, dict) or not isinstance(after, dict):
		return [{"field": prefix or "value", "before": _clip(before), "after": _clip(after)}]
	changes: list[dict] = []
	for key in sorted(set(before.keys()) | set(after.keys())):
		if not prefix and key in IGNORED_NODE_KEYS:
			continue
		if key in LAYOUT_KEYS:
			continue
		path = f"{prefix}.{key}" if prefix else str(key)
		b_val = before.get(key)
		a_val = after.get(key)
		if b_val != a_val:
			if isinstance(b_val, dict) and isinstance(a_val, dict):
				changes.extend(_diff_dicts(b_val, a_val, path))
			else:
				changes.append({"field": path, "before": _clip(b_val), "after": _clip(a_val)})
	return changes


def _layout_changed(before: dict, after: dict) -> bool:
	for key in LAYOUT_KEYS:
		if before.get(key) != after.get(key):
			return True
	return False


def diff_flow_graphs(before_raw: dict | str | None, after_raw: dict | str | None) -> dict:
	"""Compute a structured semantic diff between two flow definitions."""
	before = _parse_graph(before_raw)
	after = _parse_graph(after_raw)
	b_nodes = _nodes_by_id(before)
	a_nodes = _nodes_by_id(after)

	nodes_added = [
		{"id": nid, "type": a_nodes[nid].get("type", ""), "label": _node_label(a_nodes[nid])}
		for nid in sorted(set(a_nodes) - set(b_nodes))
	]
	nodes_removed = [
		{"id": nid, "type": b_nodes[nid].get("type", ""), "label": _node_label(b_nodes[nid])}
		for nid in sorted(set(b_nodes) - set(a_nodes))
	]

	nodes_modified: list[dict] = []
	layout_only_changes = 0
	for nid in sorted(set(b_nodes) & set(a_nodes)):
		changes = _diff_dicts(b_nodes[nid], a_nodes[nid])
		if changes:
			nodes_modified.append({
				"id": nid,
				"type": a_nodes[nid].get("type", ""),
				"label": _node_label(a_nodes[nid]),
				"changes": changes[:50],
			})
		elif _layout_changed(b_nodes[nid], a_nodes[nid]):
			layout_only_changes += 1

	b_edges = _extract_edges(b_nodes)
	a_edges = _extract_edges(a_nodes)
	edges_added = [
		{"from_id": f, "pointer": p, "to_id": t} for f, p, t in sorted(a_edges - b_edges)
	]
	edges_removed = [
		{"from_id": f, "pointer": p, "to_id": t} for f, p, t in sorted(b_edges - a_edges)
	]

	metadata_changes: list[dict] = []
	if before.get("entry") != after.get("entry"):
		metadata_changes.append({"field": "entry", "before": before.get("entry"), "after": after.get("entry")})
	for key in sorted((set(before.keys()) | set(after.keys())) - IGNORED_TOP_KEYS):
		if before.get(key) != after.get(key):
			metadata_changes.extend(_diff_dicts(before.get(key), after.get(key), key))

	total = (
		len(nodes_added)
		+ len(nodes_removed)
		+ len(nodes_modified)
		+ len(edges_added)
		+ len(edges_removed)
		+ len(metadata_changes)
	)
	truncated = total > MAX_DIFF_ITEMS

	return {
		"summary": {
			"nodes_added": len(nodes_added),
			"nodes_removed": len(nodes_removed),
			"nodes_modified": len(nodes_modified),
			"edges_added": len(edges_added),
			"edges_removed": len(edges_removed),
			"metadata_changed": len(metadata_changes),
			"layout_only_changes": layout_only_changes,
			"identical": total == 0 and layout_only_changes == 0,
		},
		"nodes_added": nodes_added[:MAX_DIFF_ITEMS],
		"nodes_removed": nodes_removed[:MAX_DIFF_ITEMS],
		"nodes_modified": nodes_modified[:MAX_DIFF_ITEMS],
		"edges_added": edges_added[:MAX_DIFF_ITEMS],
		"edges_removed": edges_removed[:MAX_DIFF_ITEMS],
		"metadata_changes": metadata_changes[:MAX_DIFF_ITEMS],
		"truncated": truncated,
	}
