"""Bounded concurrent execution for Flow ``parallel`` nodes and ``foreach`` (mode='parallel')."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from huf.ai.flow.catalog import node_registry
from huf.ai.flow.nodes.retry import policy_of as retry_policy_of
from huf.ai.flow.parallel.context import (
	_WRITES_KEY,
	FlowWorkerContext,
	check_output_budget,
	merge_worker_contexts,
)
from huf.ai.graph.executor import GraphContext
from huf.ai.graph.scheduler import DEFAULT_MAX_GRAPH_CONCURRENCY, run_bounded
from huf.ai.graph.validation.parallel_checks import is_disallowed_concurrent_node
from huf.ai.transaction import commit_if_background


def _start_cancel_poller(
	flow_run: Any,
	cancel_event: threading.Event,
	interval_s: float = 0.25,
) -> tuple[threading.Event, threading.Event]:
	"""Poll ``run_cancelled`` on the orchestrator side until ``stop_poll`` is set."""
	stop_poll = threading.Event()
	external_cancel = threading.Event()
	run_name = getattr(flow_run, "name", None)
	if not run_name or isinstance(run_name, str) and run_name.startswith("_fake"):
		return stop_poll, external_cancel

	def _poll() -> None:
		from huf.ai.flow.engine import run_cancelled

		while not stop_poll.wait(interval_s):
			try:
				if run_cancelled(run_name):
					external_cancel.set()
					cancel_event.set()
					return
			except Exception:  # noqa: BLE001
				return

	t = threading.Thread(target=_poll, daemon=True, name=f"huf-cancel-{run_name}")
	t.start()
	return stop_poll, external_cancel


def _run_concurrent_sub_chain(
	worker_flow_run: Any,
	worker_settings: dict,
	worker_ctx: GraphContext,
	node_ids: list[str],
	cancel_event: threading.Event,
) -> dict:
	"""Execute one branch or foreach-item chain inside a worker thread."""
	from huf.ai.flow import engine

	by_id = engine._flow_nodes_by_id(worker_settings)
	cursor = node_ids[0] if node_ids else None
	max_hops = len(node_ids) + 2
	hops = 0
	last_result: dict = {"status": "success", "output": None}

	while cursor is not None:
		if cancel_event.is_set():
			return {"status": "failed", "error": "cancelled"}
		hops += 1
		if hops > max_hops:
			return {"status": "failed", "error": "The steps inside this branch kept going without ending."}

		node = by_id.get(cursor)
		if node is None:
			return {"status": "failed", "error": f"Step {cursor!r} no longer exists."}
		if is_disallowed_concurrent_node(node):
			return {"status": "failed", "error": f"Step '{node.get('id')}' ({node.get('type')}) cannot run inside a parallel branch."}
		if retry_policy_of(node):
			return {"status": "failed", "error": f"Step '{node.get('id')}' has retry enabled, which is not allowed inside a parallel branch."}

		last_result = engine._execute_node(worker_flow_run, node, worker_settings)
		if last_result.get("status") == "waiting":
			return {"status": "failed", "error": f"Step '{node.get('id')}' tried to pause/defer inside a parallel branch."}

		worker_ctx.record_output(cursor, last_result.get("output", last_result.get("result")))
		if last_result.get("status") == "failed":
			on_error = node.get("on_error")
			if not on_error:
				return last_result
			cursor = on_error
			continue

		if node_registry.routing_for(node.get("type"), engine.NODE_ROUTING) == engine.RoutingMode.SELF_ROUTED:
			cursor = last_result.get("next_node_id")
		else:
			cursor = node.get("next")

	return last_result


def _extract_worker_diff(worker_ctx: GraphContext, orig_output_keys: set[str], orig_data: dict, orig_writes: int) -> dict:
	node_outputs = {k: v for k, v in worker_ctx.node_outputs.items() if k not in orig_output_keys}
	data_diff = {k: v for k, v in worker_ctx.data.items() if k not in orig_data or orig_data[k] != v}
	writes_delta = max(0, int(worker_ctx.data.get(_WRITES_KEY) or 0) - orig_writes)
	return {"node_outputs": node_outputs, "data_diff": data_diff, "writes_delta": writes_delta}


def _contract_limits(settings: dict) -> dict:
	from huf.ai.flow import engine

	run_ctx = engine._run_context(settings)
	if run_ctx is None:
		return {}
	defn = getattr(run_ctx, "definition", None) or {}
	return (defn.get("contract") or {}).get("limits") or {}


def _graph_semaphore(settings: dict) -> threading.BoundedSemaphore:
	sem = settings.get("_graph_semaphore")
	if sem is None:
		sem = threading.BoundedSemaphore(DEFAULT_MAX_GRAPH_CONCURRENCY)
		settings["_graph_semaphore"] = sem
	return sem


def exec_parallel(
	flow_run: Any,
	node: dict,
	config: dict,
	settings: dict,
	*,
	context_factory: Callable | None = None,
) -> dict:
	"""Execute a Flow ``parallel`` node over ``config.branches``."""
	from huf.ai.flow import engine

	node_id = node.get("id") or "parallel"
	ctx = engine._context_of(flow_run, settings)
	branches = config.get("branches") or []
	join = config.get("join") or "all"
	on_branch_error = config.get("on_branch_error") or "fail"

	if not branches:
		out = {"branches_completed": 0, "join": join, "branches": [], "results": []}
		return {"status": "success", "result": out, "output": out}

	limits = _contract_limits(settings)
	contract_cap = int(limits.get("max_parallel_calls") or 16)
	max_parallel = int(config.get("max_parallel_calls") or min(4, contract_cap))
	if max_parallel > contract_cap:
		return {"status": "failed", "error": f"Parallel step '{node_id}' max_parallel_calls ({max_parallel}) exceeds contract limit ({contract_cap})."}

	default_timeout = float(config["branch_timeout_s"]) if config.get("branch_timeout_s") is not None else None
	branch_opts = config.get("branch_options") if isinstance(config.get("branch_options"), list) else []
	per_task_timeouts: list[float | None] = []
	for idx in range(len(branches)):
		opt = branch_opts[idx] if idx < len(branch_opts) and isinstance(branch_opts[idx], dict) else {}
		t = opt.get("timeout_s")
		per_task_timeouts.append(float(t) if t is not None else default_timeout)

	orig_output_keys = set(ctx.node_outputs)
	orig_data = dict(ctx.data)
	orig_writes = int(ctx.data.get(_WRITES_KEY) or 0)

	worker_factory = FlowWorkerContext(flow_run, settings, context_factory=context_factory)
	cancel_event = threading.Event()
	sem = _graph_semaphore(settings)

	commit_if_background()
	stop_poll, external_cancel = _start_cancel_poller(flow_run, cancel_event)

	def _run_branch(branch_ids: list[str]) -> dict:
		def _inner(w_flow_run, w_settings, w_ctx):
			res = _run_concurrent_sub_chain(w_flow_run, w_settings, w_ctx, branch_ids, cancel_event)
			ok = res.get("status") == "success"
			diff = _extract_worker_diff(w_ctx, orig_output_keys, orig_data, orig_writes) if ok else {}
			return {
				"ok": ok,
				"output": res.get("output", res.get("result")),
				"error": res.get("error"),
				"diff": diff,
			}

		return worker_factory.run(_inner, ctx)

	try:
		tasks = [(lambda b=branch: _run_branch(b)) for branch in branches]
		bounded = run_bounded(
			tasks,
			max_workers=min(max_parallel, len(branches)),
			graph_semaphore=sem,
			timeout_s=default_timeout,
			per_task_timeouts=per_task_timeouts,
			cancel_event=cancel_event,
			join=join,
			on_branch_error=on_branch_error,
			is_ok=lambda r: bool(r.get("ok")),
		)
	finally:
		stop_poll.set()
		commit_if_background()

	diffs: list[dict] = []
	branch_summaries: list[dict] = []
	if external_cancel.is_set():
		return {"status": "failed", "error": "cancelled"}

	results: list[Any] = []
	succeeded_indices: list[int] = []
	first_error: str | None = None

	for item in bounded:
		val = item.value if isinstance(item.value, dict) else {}
		if item.ok:
			succeeded_indices.append(item.index)
			out_val = val.get("output")
			results.append(out_val)
			branch_summaries.append({"index": item.index, "ok": True, "output": out_val})
			diffs.append(val.get("diff") or {})
		else:
			err = "branch timed out" if item.timed_out else (val.get("error") or item.error or "branch failed")
			if first_error is None:
				first_error = f"branch {item.index}: {err}"
			results.append(None)
			branch_summaries.append({"index": item.index, "ok": False, "error": err, "timed_out": item.timed_out})

	if join == "all" and on_branch_error != "continue" and first_error is not None:
		return {"status": "failed", "error": f"Parallel step '{node_id}' failed: {first_error}"}

	merge_err = merge_worker_contexts(ctx, diffs, node_id=node_id, max_writes=limits.get("max_writes"))
	if merge_err:
		return {"status": "failed", "error": merge_err}

	if join == "any":
		if not succeeded_indices:
			return {"status": "failed", "error": f"Parallel step '{node_id}' failed (join=any): {first_error or 'all branches failed'}"}
		winner_idx = succeeded_indices[0]
		out = {
			"branches_completed": len(succeeded_indices),
			"join": join,
			"winner_index": winner_idx,
			"winner_output": results[winner_idx],
			"branches": branch_summaries,
		}
	else:
		out = {
			"branches_completed": len(succeeded_indices),
			"join": join,
			"branches": branch_summaries,
			"results": results,
		}

	budget_err = check_output_budget(out, limits)
	if budget_err:
		return {"status": "failed", "error": budget_err}

	engine._persist_context(flow_run, ctx, settings)
	return {"status": "success", "result": out, "output": out}


def exec_foreach_parallel(
	flow_run: Any,
	node: dict,
	config: dict,
	settings: dict,
	items: list,
	*,
	context_factory: Callable | None = None,
) -> dict:
	"""Execute a Flow ``foreach`` node concurrently (``config.mode == 'parallel'``)."""
	from huf.ai.flow import engine

	node_id = node.get("id") or "foreach"
	ctx = engine._context_of(flow_run, settings)
	body_ids = config.get("body") or []
	collect_ref = config.get("collect")
	on_item_error = config.get("on_item_error", "fail")
	item_var = config.get("item_var") or "item"
	index_var = config.get("index_var") or "index"

	limits = _contract_limits(settings)
	contract_cap = int(limits.get("max_parallel_calls") or 16)
	max_parallel = int(config.get("max_parallel_calls") or min(4, contract_cap))
	if max_parallel > contract_cap:
		return {"status": "failed", "error": f"Loop step '{node_id}' max_parallel_calls ({max_parallel}) exceeds contract limit ({contract_cap})."}

	timeout_s = float(config["timeout_s"]) if config.get("timeout_s") is not None else None
	orig_writes = int(ctx.data.get(_WRITES_KEY) or 0)

	worker_factory = FlowWorkerContext(flow_run, settings, context_factory=context_factory)
	cancel_event = threading.Event()
	sem = _graph_semaphore(settings)

	commit_if_background()
	stop_poll, external_cancel = _start_cancel_poller(flow_run, cancel_event)

	def _run_item(idx: int, item: Any) -> dict:
		def _inner(w_flow_run, w_settings, w_ctx):
			w_ctx.push_foreach(item, idx)
			w_ctx.data[item_var] = item
			w_ctx.data[index_var] = idx
			w_ctx.loop_vars = set(w_ctx.loop_vars) | {item_var, index_var}
			try:
				res = _run_concurrent_sub_chain(w_flow_run, w_settings, w_ctx, body_ids, cancel_event)
				if res.get("status") != "success":
					return {"ok": False, "error": res.get("error")}
				collected = w_ctx.resolve(collect_ref) if collect_ref is not None else None
				writes_delta = max(0, int(w_ctx.data.get(_WRITES_KEY) or 0) - orig_writes)
				return {"ok": True, "collected": collected, "writes_delta": writes_delta}
			finally:
				w_ctx.pop_foreach()

		return worker_factory.run(_inner, ctx)

	try:
		tasks = [(lambda idx=idx, item=item: _run_item(idx, item)) for idx, item in enumerate(items)]
		bounded = run_bounded(
			tasks,
			max_workers=min(max_parallel, max(1, len(items))),
			graph_semaphore=sem,
			timeout_s=timeout_s,
			cancel_event=cancel_event,
			join="all",
			on_branch_error="continue" if on_item_error == "skip" else "fail",
			is_ok=lambda r: bool(r.get("ok")),
		)
	finally:
		stop_poll.set()
		commit_if_background()

	if external_cancel.is_set():
		return {"status": "failed", "error": "cancelled"}

	results: list[Any] = []
	skipped: list[dict] = []
	diffs: list[dict] = []

	for item_res in bounded:
		val = item_res.value if isinstance(item_res.value, dict) else {}
		if not item_res.ok:
			err = "timed out" if item_res.timed_out else (val.get("error") or item_res.error or "item failed")
			if on_item_error == "skip":
				skipped.append({"index": item_res.index, "error": err})
				continue
			return {"status": "failed", "error": f"Loop step '{node_id}' stopped at item {item_res.index + 1}: {err}"}
		results.append(val.get("collected"))
		diffs.append({"writes_delta": val.get("writes_delta") or 0})

	merge_err = merge_worker_contexts(ctx, diffs, node_id=node_id, max_writes=limits.get("max_writes"))
	if merge_err:
		return {"status": "failed", "error": merge_err}

	budget_err = check_output_budget(results, limits)
	if budget_err:
		return {"status": "failed", "error": budget_err}

	engine._persist_context(flow_run, ctx, settings)
	return {"status": "success", "result": results, "output": results, "skipped": skipped}
