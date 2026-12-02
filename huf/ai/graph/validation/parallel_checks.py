"""Parallel branch & concurrent foreach validation checks."""

from __future__ import annotations

from frappe import _

from huf.ai.graph.validation.result import ValidationError

DISALLOWED_CONCURRENT_BODY_TYPES: frozenset[str] = frozenset(
	{
		"wait",
		"human.approval",
		"code.run",
		"parallel",
		"stop",
		"handoff",
		"output",
	}
)


def is_disallowed_concurrent_node(node: dict) -> bool:
	"""True if ``node`` cannot execute inside a parallel branch or foreach body in Flows."""
	ntype = node.get("type")
	if ntype in DISALLOWED_CONCURRENT_BODY_TYPES:
		return True
	if ntype == "flow.call":
		mode = (node.get("config") or {}).get("mode")
		return mode == "wait"
	return False


def _non_branch_reachable(graph: dict, nodes_by_id: dict[str, dict], targets_fn, entry_roots_fn) -> set[str]:
	"""All node ids reachable from entry without entering ``parallel.config.branches``."""
	seen: set[str] = set()
	stack = list(entry_roots_fn(graph))
	while stack:
		nid = stack.pop()
		if not nid or nid in seen or nid not in nodes_by_id:
			continue
		seen.add(nid)
		node = nodes_by_id[nid]
		for field, target in targets_fn(node):
			if node.get("type") == "parallel" and field.startswith("config.branches"):
				continue
			stack.append(target)
	return seen


def _branch_subtree(branch: list[str], nodes_by_id: dict[str, dict], targets_fn, stop_at: str | None) -> set[str]:
	"""All node ids belonging to a single branch chain (stopping before ``stop_at``)."""
	members: set[str] = set()
	stack = [nid for nid in branch if isinstance(nid, str)]
	while stack:
		nid = stack.pop()
		if not nid or nid == stop_at or nid in members or nid not in nodes_by_id:
			continue
		members.add(nid)
		for _field, target in targets_fn(nodes_by_id[nid]):
			stack.append(target)
	return members


def _downstream_of(start_id: str | None, nodes_by_id: dict[str, dict], targets_fn) -> set[str]:
	"""All node ids reachable from ``start_id`` (inclusive)."""
	seen: set[str] = set()
	stack = [start_id] if start_id else []
	while stack:
		nid = stack.pop()
		if not nid or nid in seen or nid not in nodes_by_id:
			continue
		seen.add(nid)
		for _field, target in targets_fn(nodes_by_id[nid]):
			stack.append(target)
	return seen


def check_parallel_rules(
	graph: dict,
	nodes_by_id: dict[str, dict],
	targets_fn,
	entry_roots_fn,
	iter_refs_fn,
	ref_root_fn,
) -> list[ValidationError]:
	"""Structural checks for ``parallel`` nodes across both Procedure and Flow profiles."""
	errors: list[ValidationError] = []
	main_reachable = _non_branch_reachable(graph, nodes_by_id, targets_fn, entry_roots_fn)

	for nid, node in nodes_by_id.items():
		if node.get("type") != "parallel":
			continue
		cfg = node.get("config") or {}
		branches = cfg.get("branches") or []
		join = cfg.get("join", "all")
		next_id = node.get("next")

		seen_in_parallel: set[str] = set()
		all_members: set[str] = set()
		for bi, branch in enumerate(branches):
			if not isinstance(branch, list):
				continue
			members = _branch_subtree(branch, nodes_by_id, targets_fn, next_id)
			for mid in members:
				if mid in seen_in_parallel:
					errors.append(
						ValidationError(
							"PARALLEL_BRANCH_REUSE",
							mid,
							f"config.branches[{bi}]",
							f"node {mid!r} is used in more than one branch of parallel node {nid!r}",
						)
					)
				seen_in_parallel.add(mid)
				if mid in main_reachable:
					errors.append(
						ValidationError(
							"PARALLEL_BRANCH_MAIN_REACHABLE",
							mid,
							f"config.branches[{bi}]",
							f"branch node {mid!r} of parallel node {nid!r} is reachable from the main chain",
						)
					)
			all_members.update(members)

		if join == "any" and next_id and all_members:
			for down_id in _downstream_of(next_id, nodes_by_id, targets_fn):
				down_node = nodes_by_id.get(down_id)
				if not down_node:
					continue
				for path, ref in iter_refs_fn(down_node.get("config") or {}, "config"):
					root = ref_root_fn(ref)
					if root in all_members:
						errors.append(
							ValidationError(
								"PARALLEL_ANY_BRANCH_REFERENCE",
								down_id,
								path,
								f"node {down_id!r} references branch node {root!r} after parallel {nid!r} with join='any'",
							)
						)
	return errors


def flow_parallel_body_issues(nodes: list[dict], existing_loop_ids: set[str] | None = None) -> list:
	"""Flow-mode publish issues for disallowed step types inside ``parallel.branches`` and ``foreach.body``."""
	from huf.ai.flow.nodes.retry import policy_of
	from huf.ai.graph.validation.flow_validation import FlowIssue

	by_id = {n.get("id"): n for n in nodes if isinstance(n, dict) and n.get("id")}
	issues: list[FlowIssue] = []

	def _check_member(node_id: str, container_label: str, *, allow_existing_loop_wait: bool) -> None:
		node = by_id.get(node_id)
		if not isinstance(node, dict):
			return
		ntype = node.get("type")
		if ntype == "wait" and not allow_existing_loop_wait:
			issues.append(
				FlowIssue(
					node_id,
					"type",
					"WAIT_IN_PARALLEL",
					_("A Wait step cannot be inside {0}. Move it outside.").format(container_label),
				)
			)
		elif ntype != "wait" and is_disallowed_concurrent_node(node):
			issues.append(
				FlowIssue(
					node_id,
					"type",
					"DISALLOWED_IN_PARALLEL",
					_("This step type cannot be inside {0}. Move it outside.").format(container_label),
				)
			)
		elif policy_of(node) and not allow_existing_loop_wait:
			issues.append(
				FlowIssue(
					node_id,
					"retry",
					"RETRY_IN_PARALLEL",
					_("Trying again is not available inside {0}.").format(container_label),
				)
			)

	for node in nodes:
		if not isinstance(node, dict):
			continue
		ntype = node.get("type")
		cfg = node.get("config") if isinstance(node.get("config"), dict) else {}
		if ntype == "parallel":
			for branch in cfg.get("branches") or []:
				if isinstance(branch, list):
					for member_id in branch:
						_check_member(member_id, _("Parallel branches"), allow_existing_loop_wait=False)
		elif ntype == "foreach" and cfg.get("mode") == "parallel":
			for member_id in cfg.get("body") or []:
				_check_member(member_id, _("Repeat for each item"), allow_existing_loop_wait=True)

	return issues
