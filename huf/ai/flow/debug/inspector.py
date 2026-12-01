"""Variable inspection, override validation, and breakpoint/fork resume for Test runs."""

from __future__ import annotations

import json
from collections import deque
from typing import Any

import frappe
from frappe import _

from huf.ai.flow.debug.breakpoints import BREAKPOINT_REASON, DEBUG_KEY
from huf.ai.flow.runs import park
from huf.ai.flow.runs.shape import REDACTED, data_of_viewer, waiting_for_view
from huf.ai.flow.support import step_keys
from huf.ai.flow.support.pii import mask_for_view
from huf.ai.flow.support.trigger_sample import MASK as SAMPLE_MASK
from huf.ai.flow.testrun import STORED_TEST
from huf.ai.secrets import MASK as SECRET_MASK
from huf.ai.secrets import redact as redact_secrets

MAX_OVERRIDES_BYTES = 64 * 1024
REDACTION_SENTINELS = frozenset({SECRET_MASK, REDACTED, SAMPLE_MASK})
_FORBIDDEN_VAR_KEYS = frozenset({"__node_outputs__", "member", "foreach", "error"})
_GATEWAY_KEYS = frozenset({"gateway_event", "gateway_message_id", "gateway_channel", "gateway_name"})
_ALLOWED_OVERRIDE_KEYS = frozenset({"input", "vars", "steps", "breakpoints"})


def _require_test_run_mode(flow_run_id: str, message: str) -> None:
	run_mode = frappe.db.get_value("Agent Flow Run", flow_run_id, "run_mode")
	if str(run_mode or "") != STORED_TEST:
		frappe.throw(_(message), frappe.ValidationError)


def _load_json_dict(raw: Any) -> dict:
	if isinstance(raw, dict):
		return dict(raw)
	if not raw:
		return {}
	try:
		parsed = json.loads(raw)
	except (TypeError, ValueError):
		return {}
	return parsed if isinstance(parsed, dict) else {}


def _redact_bucket(status: str, waiting: dict, flow_id: str | None, value: Any) -> Any:
	masked = mask_for_view(redact_secrets(value))
	return data_of_viewer(status, waiting, flow_id, masked)


def _extract_input_bucket(ctx: dict) -> dict:
	from huf.ai.flow.engine import ENGINE_KEYS, _WRITES_KEY

	skip = set(ENGINE_KEYS) | {_WRITES_KEY, "_trigger", "member", "foreach", "error", "vars", "_entry_marker"} | _GATEWAY_KEYS
	return {
		k: v
		for k, v in ctx.items()
		if k not in skip and not str(k).startswith("_huf_")
	}


def _node_labels_from_doc(doc) -> dict[str, str]:
	raw = getattr(doc, "pinned_definition", None)
	graph = {}
	if raw:
		parsed = _load_json_dict(raw)
		graph = parsed.get("graph") if isinstance(parsed.get("graph"), dict) else parsed
	if not graph and getattr(doc, "flow_id", None):
		defn_raw = frappe.db.get_value("Flow Definition", doc.flow_id, "definition_json")
		graph = _load_json_dict(defn_raw)
	labels: dict[str, str] = {}
	for node in graph.get("nodes") or []:
		nid = node.get("id")
		if nid:
			labels[nid] = (node.get("data") or {}).get("label") or node.get("_label") or nid
	return labels


def get_test_run_variables_data(flow_run_id: str) -> dict:
	"""Return redacted, structured variables for a ``Test`` flow run."""
	_require_test_run_mode(flow_run_id, "Variable inspection is only available for Test runs.")
	doc = frappe.get_doc("Agent Flow Run", flow_run_id)
	ctx = _load_json_dict(getattr(doc, "context_json", None))
	waiting = _load_json_dict(getattr(doc, "waiting", None))
	flow_ref = getattr(doc, "flow_definition", None) or getattr(doc, "flow_id", None)

	input_bucket = _redact_bucket(doc.status, waiting, flow_ref, _extract_input_bucket(ctx))
	vars_bucket = _redact_bucket(
		doc.status,
		waiting,
		flow_ref,
		ctx.get("vars") if isinstance(ctx.get("vars"), dict) else {},
	)
	steps_bucket = _redact_bucket(
		doc.status,
		waiting,
		flow_ref,
		ctx.get("__node_outputs__") if isinstance(ctx.get("__node_outputs__"), dict) else {},
	)
	breakpoints = list(((ctx.get(DEBUG_KEY) or {}).get("breakpoints")) or [])

	return {
		"flow_run_id": doc.name,
		"flow_id": doc.flow_id,
		"run_mode": doc.run_mode,
		"status": doc.status,
		"current_node_id": doc.current_node_id,
		"waiting": waiting_for_view(waiting),
		"input": input_bucket,
		"vars": vars_bucket,
		"steps": steps_bucket,
		"breakpoints": breakpoints,
		"node_labels": _node_labels_from_doc(doc),
	}


def _contains_sentinel(value: Any) -> bool:
	if isinstance(value, str):
		return value in REDACTION_SENTINELS
	if isinstance(value, dict):
		return any(_contains_sentinel(v) for v in value.values())
	if isinstance(value, (list, tuple)):
		return any(_contains_sentinel(v) for v in value)
	return False


def _validate_overrides(raw_overrides: Any, graph: dict) -> dict:
	if raw_overrides is None:
		return {}
	if isinstance(raw_overrides, str):
		try:
			overrides = json.loads(raw_overrides)
		except (json.JSONDecodeError, TypeError) as exc:
			raise frappe.ValidationError(_("Invalid JSON for overrides.")) from exc
	else:
		overrides = raw_overrides

	if not isinstance(overrides, dict):
		raise frappe.ValidationError(_("Overrides must be an object."))
	if len(json.dumps(overrides, default=str).encode("utf-8")) > MAX_OVERRIDES_BYTES:
		raise frappe.ValidationError(_("Overrides exceed the 64 KB limit."))

	unknown = set(overrides.keys()) - _ALLOWED_OVERRIDE_KEYS
	if unknown:
		raise frappe.ValidationError(_("Unsupported override keys: {0}").format(", ".join(sorted(unknown))))
	if _contains_sentinel(overrides):
		raise frappe.ValidationError(_("Cannot submit redacted placeholder values as overrides."))

	from huf.ai.flow.engine import strip_reserved_keys

	node_ids = {n.get("id") for n in (graph.get("nodes") or []) if n.get("id")}
	cleaned: dict[str, Any] = {}

	if "input" in overrides:
		if not isinstance(overrides["input"], dict):
			raise frappe.ValidationError(_("overrides.input must be an object."))
		cleaned["input"] = strip_reserved_keys(overrides["input"], graph)

	if "vars" in overrides:
		vars_in = overrides["vars"]
		if not isinstance(vars_in, dict):
			raise frappe.ValidationError(_("overrides.vars must be an object."))
		for k in vars_in:
			if str(k).startswith("_huf_") or k in _FORBIDDEN_VAR_KEYS:
				raise frappe.ValidationError(_("Forbidden variable key: {0}").format(k))
		cleaned["vars"] = strip_reserved_keys(vars_in, graph)

	if "steps" in overrides:
		steps_in = overrides["steps"]
		if not isinstance(steps_in, dict):
			raise frappe.ValidationError(_("overrides.steps must be an object."))
		bad_steps = [k for k in steps_in if k not in node_ids]
		if bad_steps:
			raise frappe.ValidationError(_("Unknown step IDs in overrides.steps: {0}").format(", ".join(bad_steps)))
		cleaned["steps"] = dict(steps_in)

	if "breakpoints" in overrides:
		bps = overrides["breakpoints"]
		if not isinstance(bps, list) or not all(isinstance(b, str) and b in node_ids for b in bps):
			raise frappe.ValidationError(_("Invalid breakpoints in overrides."))
		cleaned["breakpoints"] = list(bps)

	return cleaned


def _apply_overrides(ctx: dict, overrides: dict) -> dict:
	out = dict(ctx)
	if "input" in overrides:
		out.update(overrides["input"])
	if "vars" in overrides:
		existing_vars = out.get("vars") if isinstance(out.get("vars"), dict) else {}
		out["vars"] = {**existing_vars, **overrides["vars"]}
	if "steps" in overrides:
		existing_steps = out.get("__node_outputs__") if isinstance(out.get("__node_outputs__"), dict) else {}
		out["__node_outputs__"] = {**existing_steps, **overrides["steps"]}
	if "breakpoints" in overrides:
		dbg = out.get(DEBUG_KEY) if isinstance(out.get(DEBUG_KEY), dict) else {}
		out[DEBUG_KEY] = {**dbg, "breakpoints": list(overrides["breakpoints"])}
	return out


def _downstream_nodes(graph: dict, start_id: str) -> set[str]:
	from huf.ai.flow.engine import effective_edges

	adj: dict[str, list[str]] = {}
	for edge in effective_edges(graph):
		src = edge.get("from")
		dst = edge.get("to")
		if src and dst:
			adj.setdefault(src, []).append(dst)

	visited: set[str] = {start_id}
	queue: deque[str] = deque([start_id])
	while queue:
		cur = queue.popleft()
		for nxt in adj.get(cur, ()):
			if nxt not in visited:
				visited.add(nxt)
				queue.append(nxt)
	return visited


def _rewind_context(ctx: dict, flow_run_id: str, graph: dict, resume_node_id: str) -> dict:
	affected = _downstream_nodes(graph, resume_node_id)
	ledger = ctx.get(step_keys.LEDGER_KEY)
	if isinstance(ledger, dict):
		open_map = ledger.get("open")
		visits_map = ledger.get("visits")
		done_map = ledger.get("done")
		for nid in affected:
			if isinstance(open_map, dict):
				open_key = open_map.pop(nid, None)
				if open_key and isinstance(done_map, dict):
					done_map.pop(open_key, None)
			prior_visits = int((visits_map or {}).get(nid) or 0) if isinstance(visits_map, dict) else 0
			if isinstance(done_map, dict):
				for v in range(prior_visits + 1):
					for attempt in range(1, 12):
						done_map.pop(step_keys.step_key(flow_run_id, nid, v * step_keys.VISIT_STRIDE + attempt), None)
			if isinstance(visits_map, dict):
				visits_map.pop(nid, None)

	outputs = ctx.get("__node_outputs__")
	if isinstance(outputs, dict):
		for nid in affected:
			outputs.pop(nid, None)

	ctx.pop("foreach", None)
	ctx.pop("error", None)
	ctx.pop("_huf_first_error", None)
	return ctx


def resume_test_run(
	flow_run_id: str,
	resume_node_id: str | None = None,
	overrides: Any = None,
) -> dict:
	"""Resume a breakpoint-parked Test run or fork a terminal Test run with overrides."""
	from huf.ai.flow.app_scope.api_guards import is_app_flow
	from huf.ai.flow.engine import (
		TERMINAL_STATUSES,
		_acquire_run_lock,
		_load_waiting,
		_pinned_version,
		_release_run_lock,
		create_flow_run,
	)
	from huf.ai.flow.engine import run_flow as engine_run_flow

	_require_test_run_mode(flow_run_id, "Only Test runs can be modified or resumed with variable overrides.")
	doc = frappe.get_doc("Agent Flow Run", flow_run_id)
	graph = _pinned_version(doc).graph
	node_ids = {n.get("id") for n in (graph.get("nodes") or []) if n.get("id")}

	if resume_node_id is not None and (not isinstance(resume_node_id, str) or resume_node_id not in node_ids):
		frappe.throw(_("Invalid resume_node_id."), frappe.ValidationError)

	cleaned_overrides = _validate_overrides(overrides, graph)

	if doc.status in TERMINAL_STATUSES:
		ctx = _apply_overrides(_load_json_dict(doc.context_json), cleaned_overrides)
		start_id = resume_node_id or doc.current_node_id
		if start_id and start_id not in node_ids:
			start_id = None
		if resume_node_id:
			ctx = _rewind_context(ctx, doc.name, graph, resume_node_id)
		bps = list(((ctx.get(DEBUG_KEY) or {}).get("breakpoints")) or [])
		forked = create_flow_run(
			flow_id=doc.flow_id,
			payload=_extract_input_bucket(ctx),
			trigger_type=doc.trigger_type or "Manual",
			mode="test",
			ignore_permissions=is_app_flow(doc.flow_id),
			debug_options={"breakpoints": bps, "start_node_id": start_id},
		)
		forked_ctx = _load_json_dict(forked.context_json)
		for key in ("vars", "__node_outputs__", DEBUG_KEY):
			if key in ctx:
				forked_ctx[key] = ctx[key]
		forked.db_set("context_json", json.dumps(forked_ctx, default=str))
		engine_run_flow(forked.name)
		forked.reload()
		return {
			"flow_run_id": forked.name,
			"forked_from": doc.name,
			"status": forked.status,
			"current_node_id": forked.current_node_id,
		}

	if not _acquire_run_lock(flow_run_id):
		frappe.throw(_("This run is being updated right now. Refresh to see where it stands."))

	try:
		doc = frappe.get_doc("Agent Flow Run", flow_run_id)
		_require_test_run_mode(flow_run_id, "Only Test runs can be modified or resumed with variable overrides.")
		waiting = _load_waiting(doc)
		if doc.status != park.WAIT_STATUS or waiting.get("reason") != BREAKPOINT_REASON:
			frappe.throw(
				_("This run cannot be resumed from the debugger in its current state."),
				frappe.ValidationError,
			)

		ctx = _apply_overrides(_load_json_dict(doc.context_json), cleaned_overrides)
		updates: dict[str, Any] = {}
		if resume_node_id and resume_node_id != doc.current_node_id:
			ctx = _rewind_context(ctx, doc.name, graph, resume_node_id)
			updates = {
				"current_node_id": resume_node_id,
				"hop_count": 0,
				"last_error": "",
				"resume_at": None,
				"waiting": json.dumps({**waiting, "node_id": resume_node_id}, default=str),
			}
		updates["context_json"] = json.dumps(ctx, default=str)
		doc.db_set(updates)
		frappe.db.commit()  # nosemgrep
	finally:
		_release_run_lock(flow_run_id)

	park.wake_run(flow_run_id, reason="breakpoint_resume", enqueue=False)
	doc.reload()
	return {
		"flow_run_id": doc.name,
		"status": doc.status,
		"current_node_id": doc.current_node_id,
	}
