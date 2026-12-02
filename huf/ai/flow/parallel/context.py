"""Thread-safe worker context, isolation, and deterministic merge for parallel Flow execution."""

from __future__ import annotations

import contextvars
import copy
from collections.abc import Callable
from typing import Any

import frappe

from huf.ai.graph.executor import GraphContext
from huf.ai.output_budget import OutputBudget, OutputBudgetExceeded, enforce_output_budget

_WRITES_KEY = "_doc_create_count"
_ENGINE_KEYS = frozenset(
	{"_step_results", "_node_outputs", "_current_node", "_last_error", "node_outputs", "__node_outputs__"}
)


def _is_engine_key(key: Any) -> bool:
	s = str(key)
	return s in _ENGINE_KEYS or s == _WRITES_KEY or s.startswith("_huf_")


def _safe_deepcopy(val: Any) -> Any:
	try:
		return copy.deepcopy(val)
	except Exception:  # noqa: BLE001
		if isinstance(val, dict):
			return dict(val)
		if isinstance(val, list):
			return list(val)
		return val


def branch_context_copy(ctx: GraphContext) -> GraphContext:
	"""Deep-copy ``data``, ``node_outputs``, ``foreach_frames``, and ``loop_vars`` for one worker."""
	cloned = GraphContext(
		_safe_deepcopy(dict(ctx.data)),
		run_id=ctx.run_id,
		mode=ctx.mode,
		metadata=_safe_deepcopy(dict(ctx.metadata)),
	)
	cloned.node_outputs = _safe_deepcopy(dict(ctx.node_outputs))
	cloned.foreach_frames = _safe_deepcopy(list(ctx.foreach_frames))
	cloned.loop_vars = set(ctx.loop_vars)
	cloned.step_ids = getattr(ctx, "step_ids", frozenset())
	return cloned


class WorkerFlowRunProxy:
	"""Read-only proxy around ``flow_run`` for worker threads.

	Workers never write to the ``Agent Flow Run`` row and use isolated conversations
	(``conversation = None``) so concurrent ``agent.run`` branches do not contend on locks.
	"""

	_is_parallel_worker = True

	def __init__(self, flow_run: Any):
		self._target = flow_run
		self.conversation = None
		self.recorded_db_sets: dict[str, Any] = {}

	def __getattr__(self, name: str) -> Any:
		return getattr(self._target, name)

	def db_set(self, field: str, value: Any, *args, **kwargs) -> None:
		self.recorded_db_sets[field] = value

	def save(self, *args, **kwargs) -> None:
		return None


def _safe_frappe_attr(obj: Any, attr: str, default: Any = None) -> Any:
	try:
		return getattr(obj, attr, default)
	except RuntimeError:
		return default


def _default_frappe_worker_runner(
	site: str | None,
	sites_path: str | None,
	user: str | None,
	lang: str | None,
	in_test: bool,
	mute_emails: bool,
	step_test_active: bool,
	fn: Callable[[], Any],
) -> Any:
	"""Run ``fn`` with a thread-local Frappe DB connection, committing on success or rolling back on error."""
	created_local = False
	if site and not _safe_frappe_attr(getattr(frappe, "local", None), "site", None):
		created_local = True
		init_kwargs = {"site": site}
		if sites_path:
			init_kwargs["sites_path"] = sites_path
		frappe.init(**init_kwargs)
		frappe.connect()
	try:
		if created_local:
			if user:
				frappe.set_user(user)
			if lang:
				frappe.local.lang = lang
			frappe.flags.in_test = in_test
			frappe.flags.mute_emails = mute_emails
		if step_test_active:
			from huf.ai.flow.testrun import gate as test_gate

			with test_gate.step_test_scope():
				res = fn()
		else:
			res = fn()
		if created_local and _safe_frappe_attr(getattr(frappe, "local", None), "db", None):
			frappe.db.commit()
		return res
	except Exception:
		if created_local and _safe_frappe_attr(getattr(frappe, "local", None), "db", None):
			frappe.db.rollback()
		raise
	finally:
		if created_local:
			frappe.destroy()


class FlowWorkerContext:
	"""Captures parent thread state and runs worker callables in an isolated thread context."""

	def __init__(self, flow_run: Any, settings: dict, *, context_factory: Callable | None = None):
		self.flow_run = flow_run
		self.settings = settings
		self.context_factory = context_factory
		self.parent_ctxvars = contextvars.copy_context()

		local = getattr(frappe, "local", None)
		self.site = _safe_frappe_attr(local, "site", None)
		self.sites_path = _safe_frappe_attr(local, "sites_path", None)
		self.user = _safe_frappe_attr(getattr(frappe, "session", None), "user", None)
		self.lang = _safe_frappe_attr(local, "lang", None)
		flags = getattr(frappe, "flags", None)
		self.in_test = bool(_safe_frappe_attr(flags, "in_test", False))
		self.mute_emails = bool(_safe_frappe_attr(flags, "mute_emails", False))
		try:
			from huf.ai.flow.testrun import gate as test_gate

			self.step_test_active = bool(self.site and test_gate.step_test_active())
		except Exception:  # noqa: BLE001
			self.step_test_active = False

	def run(self, fn: Callable[[Any, dict, GraphContext], Any], parent_ctx: GraphContext) -> Any:
		"""Execute ``fn(worker_flow_run, worker_settings, worker_ctx)`` in an isolated thread context."""
		worker_ctx = branch_context_copy(parent_ctx)
		if self.context_factory is not None:
			worker_flow_run, worker_settings = self.context_factory(self.flow_run, self.settings, worker_ctx)
			return self.parent_ctxvars.copy().run(fn, worker_flow_run, worker_settings, worker_ctx)

		worker_flow_run = WorkerFlowRunProxy(self.flow_run)
		worker_settings = copy.copy(self.settings)
		worker_settings["_parallel_worker"] = True
		worker_settings["context"] = worker_ctx
		if hasattr(worker_settings, "flow_run"):
			worker_settings.flow_run = worker_flow_run
		if hasattr(worker_settings, "context"):
			worker_settings.context = worker_ctx
		if hasattr(worker_settings, "conversation"):
			worker_settings.conversation = None

		def _invoke():
			return fn(worker_flow_run, worker_settings, worker_ctx)

		return self.parent_ctxvars.copy().run(
			_default_frappe_worker_runner,
			self.site,
			self.sites_path,
			self.user,
			self.lang,
			self.in_test,
			self.mute_emails,
			self.step_test_active,
			_invoke,
		)


def merge_worker_contexts(
	parent_ctx: GraphContext,
	worker_diffs: list[dict],
	*,
	node_id: str,
	max_writes: int | None = None,
) -> str | None:
	"""Merge worker ``node_outputs``, additive ``_WRITES_KEY``, and non-conflicting user ``data``.

	Returns an error message string if a conflict or write-cap breach occurs, else ``None``.
	"""
	base_writes = int(parent_ctx.data.get(_WRITES_KEY) or 0)
	writes_delta = 0
	user_writes: dict[str, Any] = {}

	for diff in worker_diffs:
		writes_delta += int(diff.get("writes_delta") or 0)
		for key, value in (diff.get("data_diff") or {}).items():
			if _is_engine_key(key):
				continue
			if key in user_writes and user_writes[key] != value:
				return f"Parallel step '{node_id}' branches wrote conflicting values for '{key}'."
			user_writes[key] = value

	total_writes = base_writes + writes_delta
	if max_writes is not None and total_writes > max_writes:
		return f"Parallel step '{node_id}' exceeded max_writes ({total_writes} > {max_writes})."

	for diff in worker_diffs:
		for key, value in (diff.get("node_outputs") or {}).items():
			parent_ctx.node_outputs[key] = value

	for key, value in user_writes.items():
		parent_ctx.data[key] = value
		parent_ctx.dirty = True

	if writes_delta:
		parent_ctx.data[_WRITES_KEY] = total_writes
		parent_ctx.dirty = True
	return None


def check_output_budget(value: Any, contract_limits: dict) -> str | None:
	"""Enforce ``max_output_bytes`` on aggregated parallel/foreach results."""
	max_bytes = contract_limits.get("max_output_bytes")
	if max_bytes is None:
		return None
	try:
		target = value if isinstance(value, list) else [value]
		enforce_output_budget(target, budget=OutputBudget(max_bytes=int(max_bytes)))
	except OutputBudgetExceeded as exc:
		return str(exc)
	return None
