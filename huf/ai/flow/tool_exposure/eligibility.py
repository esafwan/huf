# Copyright (c) 2026, Tridz Technologies Pvt Ltd and contributors
# For license information, please see license.txt

"""Eligibility, naming, and schema validation for exposing a Flow Definition as an Agent tool."""

from __future__ import annotations

import json
import re
from typing import Any

import frappe
from frappe import _

FLOW_TOOL_PREFIX = "flow__"
MAX_TOOL_NAME_LEN = 64
MAX_SLUG_LEN = MAX_TOOL_NAME_LEN - len(FLOW_TOOL_PREFIX)
MAX_SCHEMA_BYTES = 16 * 1024
MAX_SCHEMA_PROPERTIES = 32

VALID_EXECUTION_MODES: tuple[str, ...] = ("sync", "async_handle")

DISALLOWED_FLOW_TOOL_NODE_TYPES: frozenset[str] = frozenset(
	{
		"agent.run",
		"router.llm",
		"human.approval",
		"code.run",
		"send.message",
		"doc.create",
		"doc.update",
	}
)

RESERVED_TOOL_NAMES: frozenset[str] = frozenset(
	{
		"run_flow",
		"get_flow_run",
		"resume_flow_run",
		"approve_flow_run",
	}
)


def _parse_definition(raw: Any) -> dict:
	if isinstance(raw, dict):
		return raw
	if isinstance(raw, str) and raw.strip():
		try:
			parsed = json.loads(raw)
			return parsed if isinstance(parsed, dict) else {}
		except (json.JSONDecodeError, TypeError):
			return {}
	return {}


def sanitize_flow_tool_slug(raw_name: str | None) -> str:
	"""Normalize a flow_id or user-supplied tool_name into a safe slug <= MAX_SLUG_LEN."""
	text = (raw_name or "").strip()
	if text.startswith(FLOW_TOOL_PREFIX):
		text = text[len(FLOW_TOOL_PREFIX) :]
	slug = re.sub(r"[^a-zA-Z0-9_-]", "_", text).strip("_")
	return slug[:MAX_SLUG_LEN]


def flow_tool_name(tool_name_or_flow_id: str | None) -> str:
	"""Return the full ``flow__<slug>`` tool name (max 64 chars)."""
	slug = sanitize_flow_tool_slug(tool_name_or_flow_id)
	return f"{FLOW_TOOL_PREFIX}{slug}"


def validate_tool_name(tool_name: str | None, flow_id: str | None = None) -> str:
	"""Validate and normalize the slug for a flow tool. Raises ValueError on invalid/colliding names."""
	raw = (tool_name or "").strip() or (flow_id or "").strip()
	if not raw:
		raise ValueError("Tool Name is required when exposing a flow as a tool.")

	if raw.startswith("procedure__") or raw in RESERVED_TOOL_NAMES:
		raise ValueError(f"Tool Name '{raw}' collides with a reserved tool name.")

	slug = sanitize_flow_tool_slug(raw)
	if not slug:
		raise ValueError(f"Tool Name '{raw}' must contain alphanumeric characters.")

	full_name = f"{FLOW_TOOL_PREFIX}{slug}"
	if full_name in RESERVED_TOOL_NAMES or len(full_name) > MAX_TOOL_NAME_LEN:
		raise ValueError(f"Tool Name '{full_name}' is invalid or exceeds {MAX_TOOL_NAME_LEN} characters.")

	return slug


def validate_tool_schema(raw_schema: Any, *, label: str = "Tool Input Schema") -> dict:
	"""Validate that a tool input/output schema is a bounded JSON Schema object."""
	if raw_schema is None or (isinstance(raw_schema, str) and not raw_schema.strip()):
		return {"type": "object", "properties": {}}

	if isinstance(raw_schema, str):
		try:
			schema = json.loads(raw_schema)
		except (json.JSONDecodeError, TypeError) as exc:
			raise ValueError(f"{label} must be valid JSON: {exc}") from exc
	elif isinstance(raw_schema, dict):
		schema = raw_schema
	else:
		raise ValueError(f"{label} must be a JSON object.")

	if not isinstance(schema, dict):
		raise ValueError(f"{label} must be a JSON object.")

	schema_type = schema.get("type")
	if schema_type is not None and schema_type != "object":
		raise ValueError(f"{label} must have type 'object', got '{schema_type}'.")

	serialized = json.dumps(schema)
	if len(serialized.encode("utf-8")) > MAX_SCHEMA_BYTES:
		raise ValueError(f"{label} exceeds maximum size of {MAX_SCHEMA_BYTES} bytes.")

	props = schema.get("properties")
	if props is not None:
		if not isinstance(props, dict):
			raise ValueError(f"{label} 'properties' must be an object.")
		if len(props) > MAX_SCHEMA_PROPERTIES:
			raise ValueError(f"{label} exceeds maximum of {MAX_SCHEMA_PROPERTIES} properties.")

	return schema


def _attr(obj: Any, key: str, default: Any = None) -> Any:
	if isinstance(obj, dict):
		return obj.get(key, default)
	return getattr(obj, key, default)


def check_flow_tool_eligibility(flow_doc: Any, defn: dict | None = None) -> list[str]:
	"""Return a list of reasons why ``flow_doc`` cannot be exposed as an Agent tool (empty = eligible)."""
	problems: list[str] = []

	if _attr(flow_doc, "owner_app"):
		problems.append("App-owned flows cannot be exposed as agent tools.")

	if _attr(flow_doc, "status") != "Active":
		problems.append("Flow must be Active before it can be exposed as a tool.")

	parsed = defn if isinstance(defn, dict) else _parse_definition(_attr(flow_doc, "definition_json"))
	entry = parsed.get("entry")
	if isinstance(entry, str) and entry:
		roots = [entry]
	elif isinstance(entry, list):
		roots = [e for e in entry if isinstance(e, str) and e]
	else:
		roots = []

	node_types = {
		n.get("id"): n.get("type")
		for n in (parsed.get("nodes") or [])
		if isinstance(n, dict) and n.get("id")
	}
	is_unset = any(node_types.get(r) == "trigger.unset" for r in roots)
	if not roots or is_unset:
		problems.append("Flow must have a valid starting step (Manual trigger) to be exposed as a tool.")
	else:
		has_manual = any(
			node_types.get(r) == "trigger.manual" or not str(node_types.get(r) or "").startswith("trigger.")
			for r in roots
		)
		if not has_manual:
			problems.append("Flow must support a Manual trigger to be exposed as a tool.")

	for node in parsed.get("nodes") or []:
		if not isinstance(node, dict):
			continue
		node_type = str(node.get("type") or "")
		if node_type in DISALLOWED_FLOW_TOOL_NODE_TYPES:
			problems.append(
				f"Flow contains disallowed step type '{node_type}' (node '{node.get('id')}') for tool exposure."
			)

	return problems


def validate_flow_tool_exposure(flow_doc: Any, defn: dict | None = None) -> None:
	"""Validate all tool-exposure fields on ``flow_doc`` when ``expose_as_tool`` is enabled."""
	if not getattr(flow_doc, "expose_as_tool", 0):
		return

	problems = check_flow_tool_eligibility(flow_doc, defn)
	if problems:
		frappe.throw(
			_("Flow cannot be exposed as a tool: {0}").format("; ".join(problems)),
			title=_("Ineligible Flow for Tool Exposure"),
		)

	try:
		slug = validate_tool_name(
			getattr(flow_doc, "tool_name", None),
			getattr(flow_doc, "flow_id", None) or getattr(flow_doc, "name", None),
		)
	except ValueError as exc:
		frappe.throw(_(str(exc)), title=_("Invalid Tool Name"))

	flow_doc.tool_name = slug

	existing = frappe.db.exists(
		"Flow Definition",
		{
			"expose_as_tool": 1,
			"tool_name": slug,
			"name": ("!=", getattr(flow_doc, "name", None) or ""),
		},
	)
	if existing:
		frappe.throw(
			_("Tool Name '{0}' is already used by Flow Definition '{1}'.").format(slug, existing),
			title=_("Duplicate Flow Tool Name"),
		)

	mode = getattr(flow_doc, "tool_execution_mode", None) or "sync"
	if mode not in VALID_EXECUTION_MODES:
		frappe.throw(
			_("Invalid Tool Execution Mode '{0}'. Must be one of: {1}.").format(
				mode, ", ".join(VALID_EXECUTION_MODES)
			),
			title=_("Invalid Execution Mode"),
		)
	flow_doc.tool_execution_mode = mode

	for fieldname, label in (
		("tool_input_schema", "Tool Input Schema"),
		("tool_output_schema", "Tool Output Schema"),
	):
		raw = getattr(flow_doc, fieldname, None)
		try:
			validate_tool_schema(raw, label=label)
		except ValueError as exc:
			frappe.throw(_(str(exc)), title=_("Invalid Tool Schema"))
