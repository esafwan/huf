"""Helpers for Procedure ``parallel`` (join modes, timeouts) and ``foreach`` (parallel mode)."""

from __future__ import annotations

from huf.ai.graph.executor import ExecutionResult, ExecutionState, GraphContext, NodeSpec, Outcome
from huf.ai.graph.scheduler import (
	BranchResult,
	ParallelLimitExceeded,
	run_bounded,
	run_parallel_branches,
)


def _branch_timeouts(cfg: dict, branch_count: int, default_timeout_s: float | None) -> list[float | None] | None:
	opts = cfg.get("branch_options")
	base = cfg.get("branch_timeout_s")
	if base is not None:
		default_timeout_s = float(base)
	if not isinstance(opts, list) and base is None:
		return None
	out: list[float | None] = []
	for idx in range(branch_count):
		opt = opts[idx] if isinstance(opts, list) and idx < len(opts) and isinstance(opts[idx], dict) else {}
		t = opt.get("timeout_s")
		out.append(float(t) if t is not None else default_timeout_s)
	return out


def run_procedure_parallel(runner, node: NodeSpec, context: GraphContext, limit_exc_cls) -> Outcome:
	"""Execute a Procedure ``parallel`` node supporting ``join`` (all/any/all_settled) and ``on_branch_error``."""
	cfg = node.config
	branches = cfg.get("branches", [])
	join = cfg.get("join", "all")
	on_branch_error = cfg.get("on_branch_error", "fail")
	if not branches:
		return Outcome.succeeded({"branches_completed": 0, "join": join})

	max_parallel_calls = cfg.get("max_parallel_calls") or runner.limits.get("max_parallel_calls") or len(branches)
	timeout_ms = cfg.get("timeout_ms") or runner.limits.get("max_wall_time_ms")
	timeout_s = float(cfg["branch_timeout_s"]) if cfg.get("branch_timeout_s") is not None else (timeout_ms / 1000.0 if timeout_ms else None)
	per_task = _branch_timeouts(cfg, len(branches), timeout_s)

	branch_fns = [
		(lambda branch_ids=branch_ids, idx=idx: runner._run_branch(idx, branch_ids, context))
		for idx, branch_ids in enumerate(branches)
	]

	try:
		kwargs: dict = {
			"max_parallel_calls": max_parallel_calls,
			"graph_semaphore": runner.graph_semaphore,
			"join": join,
			"on_branch_error": on_branch_error,
			"per_task_timeouts": per_task,
		}
		if timeout_s is not None:
			kwargs["timeout_s"] = timeout_s
		results: list[BranchResult] = run_parallel_branches(branch_fns, **kwargs)
	except ParallelLimitExceeded as exc:
		raise limit_exc_cls(str(exc)) from exc

	first_failure: BranchResult | None = None
	succeeded_indices: list[int] = []
	branch_summaries: list[dict] = []

	for result in results:
		for visit_node, visit_outcome in result.visits:
			runner.recorder.node_end(visit_node, visit_outcome)
		if not result.ok:
			if first_failure is None:
				first_failure = result
			branch_summaries.append({"index": result.index, "ok": False, "error": result.error, "timed_out": result.timed_out})
			continue
		succeeded_indices.append(result.index)
		branch_summaries.append({"index": result.index, "ok": True})
		for key, value in result.node_outputs.items():
			context.node_outputs[key] = value
		for key, value in result.data_diff.items():
			if key in context.data and context.data[key] != value:
				raise limit_exc_cls(
					f"parallel '{node.id}' branches wrote conflicting values for context key '{key}'"
				)
			context.data[key] = value
			context.dirty = True

	if join == "any":
		if not succeeded_indices:
			reason = (
				"timed out" if (first_failure and first_failure.timed_out) else (first_failure.error if first_failure else "all branches failed")
			)
			return Outcome.failed(f"parallel '{node.id}' failed (join=any): {reason}")
		return Outcome.succeeded(
			{"branches_completed": len(succeeded_indices), "winner_index": succeeded_indices[0], "join": join, "branches": branch_summaries}
		)

	if join == "all_settled" or on_branch_error == "continue":
		return Outcome.succeeded({"branches_completed": len(succeeded_indices), "join": join, "branches": branch_summaries})

	if first_failure is not None:
		reason = "timed out" if first_failure.timed_out else first_failure.error
		return Outcome.failed(f"parallel '{node.id}' branch {first_failure.index} failed: {reason}")

	return Outcome.succeeded({"branches_completed": len(results), "join": join})


def run_procedure_foreach_parallel(runner, node: NodeSpec, items: list, context: GraphContext, limit_exc_cls) -> Outcome:
	"""Execute a Procedure ``foreach`` node concurrently with ``mode == 'parallel'``."""
	cfg = node.config
	body_ids = cfg["body"]
	collect_ref = cfg.get("collect")
	on_item_error = cfg.get("on_item_error", "fail")
	max_workers = int(cfg.get("max_parallel_calls") or min(4, int(runner.limits.get("max_parallel_calls") or 4)))
	timeout_s = float(cfg["timeout_s"]) if cfg.get("timeout_s") is not None else None

	def _run_item(idx: int, item):
		branch_ctx = runner._branch_context_copy(context)
		branch_ctx.push_foreach(item, idx)
		local_recorder = runner._local_recorder()
		_, sub_executor = runner._sub_executor(body_ids, listener=local_recorder)
		sub_state = ExecutionState(cursor=body_ids[0] if body_ids else None)
		try:
			sub_result = sub_executor.execute(branch_ctx, sub_state)
		except Exception as exc:  # noqa: BLE001
			return {"ok": False, "error": str(exc), "visits": local_recorder.pairs, "collected": None}
		if sub_result.status != ExecutionResult.SUCCESS:
			return {"ok": False, "error": sub_result.error, "visits": local_recorder.pairs, "collected": None}
		collected = branch_ctx.resolve(collect_ref) if collect_ref is not None else None
		return {"ok": True, "error": None, "visits": local_recorder.pairs, "collected": collected}

	tasks = [(lambda idx=idx, item=item: _run_item(idx, item)) for idx, item in enumerate(items)]
	bounded = run_bounded(
		tasks,
		max_workers=max_workers,
		graph_semaphore=runner.graph_semaphore,
		timeout_s=timeout_s,
		on_branch_error="continue" if on_item_error == "skip" else "fail",
		is_ok=lambda r: bool(r.get("ok")),
	)

	results = []
	for item_res in bounded:
		val = item_res.value if isinstance(item_res.value, dict) else {}
		for visit_node, visit_outcome in val.get("visits", []):
			runner.recorder.node_end(visit_node, visit_outcome)
		if not item_res.ok:
			if on_item_error == "skip":
				continue
			err = val.get("error") or item_res.error or "iteration failed"
			return Outcome.failed(f"foreach '{node.id}' item {item_res.index} failed: {err}")
		results.append(val.get("collected"))
	return Outcome.succeeded(results)
