# Copyright (c) 2026, Tridz Technologies Pvt Ltd and contributors
# For license information, please see license.txt

"""Runtime exposure and invocation of bound Flow Definitions as Agent tools (T4.2a/T4.2b)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import frappe

from huf.ai.flow.app_scope.api_guards import guard_flow
from huf.ai.flow.tool_exposure.eligibility import (
	check_flow_tool_eligibility,
	flow_tool_name,
)
from huf.ai.graph.executor import PinnedVersion

MAX_FLOW_TOOL_DEPTH = 3

_JSON_TYPE_CHECKS = {
	"string": str,
	"integer": int,
	"number": (int, float),
	"boolean": bool,
	"array": list,
	"object": dict,
}


@dataclass(frozen=True)
class BoundFlow:
	"""One enabled Flow binding, resolved and ready to expose as a typed tool."""

	binding_name: str
	agent: str
	flow_definition: str
	flow_id: str
	flow_name: str
	tool_name: str
	tool_description: str
	input_schema: dict
	output_schema: dict
	pinned_fingerprint: str
	execution_contract: str = "sync"
	live_send: bool = False
	priority: int = 0
	fallback_enabled: bool = False


def _parse_json_obj(raw: Any) -> dict:
	if isinstance(raw, dict):
		return raw
	if isinstance(raw, str) and raw.strip():
		try:
			parsed = json.loads(raw)
			return parsed if isinstance(parsed, dict) else {}
		except (json.JSONDecodeError, TypeError):
			return {}
	return {}


def _resolve_schemas(flow: dict, defn: dict) -> tuple[dict, dict]:
	contract = defn.get("contract") if isinstance(defn.get("contract"), dict) else {}
	input_schema = _parse_json_obj(flow.get("tool_input_schema"))
	if not input_schema:
		input_schema = _parse_json_obj(contract.get("input_schema"))
	if not input_schema:
		input_schema = {"type": "object", "properties": {}}

	output_schema = _parse_json_obj(flow.get("tool_output_schema"))
	if not output_schema:
		output_schema = _parse_json_obj(contract.get("output_schema"))
	if not output_schema:
		output_schema = {"type": "object", "properties": {}}

	return input_schema, output_schema


def _validate_args_against_schema(args: Any, schema: dict) -> str | None:
	if args is None:
		args = {}
	if not isinstance(args, dict):
		return "Tool arguments must be a JSON object."

	required = schema.get("required") or []
	if isinstance(required, list):
		for key in required:
			if key not in args:
				return f"Missing required input field '{key}'."

	props = schema.get("properties")
	if isinstance(props, dict):
		for key, val in args.items():
			if key not in props or not isinstance(props[key], dict):
				continue
			expected = props[key].get("type")
			if expected in _JSON_TYPE_CHECKS and val is not None:
				py_type = _JSON_TYPE_CHECKS[expected]
				if expected == "integer" and isinstance(val, bool):
					return f"Field '{key}' must be of type integer."
				if expected == "number" and isinstance(val, bool):
					return f"Field '{key}' must be of type number."
				if not isinstance(val, py_type):
					return f"Field '{key}' must be of type {expected}."
	return None


def get_bound_flows_for_agent(agent_name: str, *, max_items: int | None = None) -> list[BoundFlow]:
	"""Resolve eligible, enabled Flow bindings for ``agent_name``."""
	if not agent_name or (max_items is not None and max_items <= 0):
		return []

	bindings = frappe.get_all(
		"Agent Procedure Binding",
		filters={"agent": agent_name, "enabled": 1, "target_type": "Flow"},
		fields=[
			"name",
			"flow_definition",
			"pinned_fingerprint",
			"execution_contract",
			"priority",
			"fallback_enabled",
			"modified",
		],
		order_by="priority desc, modified desc",
	)
	if not bindings:
		return []

	resolved: list[BoundFlow] = []
	for binding in bindings:
		if max_items is not None and len(resolved) >= max_items:
			frappe.logger("huf").warning(
				f"Binding cap reached for agent {agent_name}; flow binding {binding.name} not exposed."
			)
			break

		flow_id = binding.get("flow_definition")
		if not flow_id:
			continue

		flow = frappe.db.get_value(
			"Flow Definition",
			flow_id,
			[
				"name",
				"flow_id",
				"flow_name",
				"status",
				"owner_app",
				"live_send",
				"expose_as_tool",
				"tool_name",
				"tool_description",
				"tool_input_schema",
				"tool_output_schema",
				"tool_execution_mode",
				"definition_json",
			],
			as_dict=True,
		)
		if not flow or not flow.get("expose_as_tool"):
			continue

		defn = _parse_json_obj(flow.get("definition_json"))
		if check_flow_tool_eligibility(flow, defn):
			continue

		input_schema, output_schema = _resolve_schemas(flow, defn)
		tool_name = flow_tool_name(flow.get("tool_name") or flow.get("flow_id") or flow_id)
		description = (flow.get("tool_description") or "").strip() or (
			f"Run the '{flow.get('flow_name') or flow_id}' flow."
		)
		contract = binding.get("execution_contract") or flow.get("tool_execution_mode") or "sync"
		if contract not in ("sync", "async_handle"):
			contract = "sync"

		resolved.append(
			BoundFlow(
				binding_name=binding.name,
				agent=agent_name,
				flow_definition=flow.get("name") or flow_id,
				flow_id=flow.get("flow_id") or flow_id,
				flow_name=flow.get("flow_name") or flow_id,
				tool_name=tool_name,
				tool_description=description,
				input_schema=input_schema,
				output_schema=output_schema,
				pinned_fingerprint=binding.get("pinned_fingerprint") or "",
				execution_contract=contract,
				live_send=bool(flow.get("live_send")),
				priority=binding.get("priority") or 0,
				fallback_enabled=bool(binding.get("fallback_enabled")),
			)
		)

	return resolved


def _extract_flow_output(flow_run) -> Any:
	ctx = _parse_json_obj(getattr(flow_run, "context_json", None))
	if not ctx:
		return None
	current_id = getattr(flow_run, "current_node_id", None)
	for container_key in ("nodes", "steps"):
		container = ctx.get(container_key)
		if isinstance(container, dict):
			if current_id and isinstance(container.get(current_id), dict):
				node_entry = container[current_id]
				if "output" in node_entry:
					return node_entry["output"]
			if "output" in container and isinstance(container["output"], dict):
				return container["output"].get("output", container["output"])
	if "output" in ctx:
		return ctx["output"]
	return ctx


def require_flow_read(flow_id: str) -> None:
	from huf.ai.flow.runs.access import require_flow_read as _require_flow_read

	_require_flow_read(flow_id)


def _fail(status: str, error: str, *, run: str | None = None) -> dict:
	return {"ok": False, "status": status, "run": run, "output": None, "error": error}


def invoke_bound_flow(bound: BoundFlow, args: dict | None, *, agent_run_id: str | None = None) -> dict:
	"""Invoke a bound Flow Definition with permission, pin, schema, and recursion guards.

	Never raises (I9). Returns ``{"ok", "status", "run", "output", "error"}``.
	"""
	depth = int(getattr(frappe.flags, "huf_flow_tool_depth", 0) or 0)
	if depth >= MAX_FLOW_TOOL_DEPTH:
		return _fail("recursion_limit", f"Flow tool recursion depth limit ({MAX_FLOW_TOOL_DEPTH}) exceeded.")

	ancestry = list(getattr(frappe.flags, "huf_flow_tool_ancestry", None) or [])
	if bound.flow_definition in ancestry:
		return _fail("recursion_limit", f"Recursive flow tool invocation detected for '{bound.flow_definition}'.")

	try:
		guard_flow(bound.flow_definition, "test")
		if not frappe.has_permission("Agent Flow Run", "create"):
			return _fail("permission_denied", "Not permitted to create Agent Flow Run.")
		require_flow_read(bound.flow_definition)
	except Exception as exc:  # noqa: BLE001
		return _fail("permission_denied", str(exc))

	flow = frappe.db.get_value(
		"Flow Definition",
		bound.flow_definition,
		["name", "status", "owner_app", "live_send", "expose_as_tool", "definition_json"],
		as_dict=True,
	)
	if not flow or not flow.get("expose_as_tool"):
		return _fail("not_exposed", f"Flow '{bound.flow_definition}' is no longer exposed as a tool.")

	defn = _parse_json_obj(flow.get("definition_json"))
	problems = check_flow_tool_eligibility(flow, defn)
	if problems:
		return _fail("ineligible", "; ".join(problems))

	current_fp = PinnedVersion.pin(defn).fingerprint
	if bound.pinned_fingerprint and current_fp != bound.pinned_fingerprint:
		return _fail(
			"stale_pin",
			"Bound flow definition has changed since it was pinned. Re-pin the binding to run it.",
		)

	schema_err = _validate_args_against_schema(args or {}, bound.input_schema)
	if schema_err:
		return _fail("invalid_input", schema_err)

	mode = "real" if (flow.get("status") == "Active" and flow.get("live_send")) else "test"

	from huf.ai.flow.engine import create_flow_run
	from huf.ai.flow.engine import run_flow as engine_run_flow

	run_name = None
	frappe.flags.huf_flow_tool_depth = depth + 1
	frappe.flags.huf_flow_tool_ancestry = ancestry + [bound.flow_definition]
	try:
		flow_run = create_flow_run(
			flow_id=bound.flow_definition,
			payload=args or {},
			trigger_type="Manual",
			ignore_permissions=False,
			mode=mode,
		)
		run_name = flow_run.name

		if bound.execution_contract == "async_handle":
			frappe.db.commit()  # nosemgrep
			frappe.enqueue(
				"huf.ai.flow.engine.run_flow",
				queue="default",
				flow_run_name=run_name,
				user=frappe.session.user,
			)
			return {
				"ok": True,
				"status": "Queued",
				"run": run_name,
				"output": {"async": True, "flow_run_id": run_name},
				"error": None,
			}

		engine_run_flow(run_name)
		flow_run.reload()
		status = str(getattr(flow_run, "status", "") or "")
		if status.startswith("Waiting"):
			return {
				"ok": True,
				"status": status,
				"run": run_name,
				"output": {
					"waiting": status,
					"resume_hint": "Use get_flow_run/resume_flow_run/approve_flow_run",
				},
				"error": None,
			}
		if status in ("Failed", "Error", "Cancelled", "Timed Out"):
			return _fail(
				status,
				getattr(flow_run, "error_message", None) or f"Flow run ended with status {status}",
				run=run_name,
			)
		return {
			"ok": True,
			"status": status or "Completed",
			"run": run_name,
			"output": _extract_flow_output(flow_run),
			"error": None,
		}
	except Exception as exc:  # noqa: BLE001 -- I9: never raise out of bound flow invocation
		frappe.logger("huf").warning(
			f"Bound flow {bound.flow_definition} ({bound.binding_name}) raised: {exc!s}\n"
			f"{frappe.get_traceback()}"
		)
		return _fail("error", str(exc), run=run_name)
	finally:
		frappe.flags.huf_flow_tool_depth = depth
		frappe.flags.huf_flow_tool_ancestry = ancestry


def make_flow_binding_tool(bound: BoundFlow, *, agent_run_id: str | None = None):
	"""Build an ``agents.FunctionTool`` wrapping ``invoke_bound_flow``."""
	import asyncio

	from agents import FunctionTool

	async def on_invoke_tool(ctx=None, args_json: str | None = None) -> str:
		try:
			if args_json is None and isinstance(ctx, str):
				args_json = ctx
				ctx = None
			args_dict = json.loads(args_json or "{}")
			run_agent_run_id = agent_run_id
			inner = getattr(ctx, "context", None)
			if isinstance(inner, dict) and inner.get("agent_run_id"):
				run_agent_run_id = inner.get("agent_run_id")

			result = await asyncio.to_thread(
				invoke_bound_flow, bound, args_dict, agent_run_id=run_agent_run_id
			)
			return json.dumps(result, default=str)
		except Exception as exc:  # noqa: BLE001
			return json.dumps(_fail("error", str(exc)))

	return FunctionTool(
		name=bound.tool_name,
		description=f"{bound.tool_description} (Bound flow {bound.flow_id}, binding {bound.binding_name}).",
		params_json_schema=bound.input_schema,
		on_invoke_tool=on_invoke_tool,
		strict_json_schema=False,
	)
