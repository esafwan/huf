# Copyright (c) 2026, Tridz Technologies Pvt Ltd and contributors
# For license information, please see license.txt

"""Whitelisted APIs for listing and configuring Flow Definitions exposed as Agent tools (T4.3)."""

from __future__ import annotations

import json
from typing import Any

import frappe
from frappe import _

from huf.ai.flow.app_scope.api_guards import guard_flow, guard_huf_read
from huf.ai.flow.tool_exposure.eligibility import (
	check_flow_tool_eligibility,
	flow_tool_name,
)
from huf.ai.graph.executor import PinnedVersion


def _parse_json(raw: Any) -> dict:
	if isinstance(raw, dict):
		return raw
	if isinstance(raw, str) and raw.strip():
		try:
			parsed = json.loads(raw)
			return parsed if isinstance(parsed, dict) else {}
		except (json.JSONDecodeError, TypeError):
			return {}
	return {}


def _serialize_schema(raw: Any) -> str | None:
	if raw is None:
		return None
	if isinstance(raw, dict):
		return json.dumps(raw)
	return str(raw)


@frappe.whitelist()
def list_tool_eligible_flows(include_ineligible: int | bool = False) -> list[dict]:
	"""List Active, Huf-native Flow Definitions eligible for Agent tool binding."""
	guard_huf_read()
	if not frappe.has_permission("Flow Definition", "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)

	rows = frappe.get_list(
		"Flow Definition",
		filters={"status": "Active"},
		fields=[
			"name",
			"flow_id",
			"flow_name",
			"description",
			"status",
			"owner_app",
			"expose_as_tool",
			"tool_name",
			"tool_description",
			"tool_input_schema",
			"tool_output_schema",
			"tool_execution_mode",
			"definition_json",
		],
		order_by="modified desc",
		limit_page_length=200,
	)

	include_all = bool(int(include_ineligible)) if isinstance(include_ineligible, (int, str)) else bool(include_ineligible)
	results: list[dict] = []

	for row in rows:
		if row.get("owner_app"):
			continue
		defn = _parse_json(row.get("definition_json"))
		problems = check_flow_tool_eligibility(row, defn)
		eligible = len(problems) == 0
		if not include_all and not eligible:
			continue

		contract = defn.get("contract") if isinstance(defn.get("contract"), dict) else {}
		input_schema = _parse_json(row.get("tool_input_schema")) or _parse_json(contract.get("input_schema"))
		output_schema = _parse_json(row.get("tool_output_schema")) or _parse_json(contract.get("output_schema"))

		results.append(
			{
				"name": row.get("name"),
				"flow_id": row.get("flow_id"),
				"flow_name": row.get("flow_name") or row.get("flow_id"),
				"description": row.get("description") or "",
				"expose_as_tool": bool(row.get("expose_as_tool")),
				"tool_name": row.get("tool_name") or row.get("flow_id"),
				"full_tool_name": flow_tool_name(row.get("tool_name") or row.get("flow_id")),
				"tool_description": row.get("tool_description") or row.get("description") or "",
				"tool_execution_mode": row.get("tool_execution_mode") or "sync",
				"tool_input_schema": input_schema or {"type": "object", "properties": {}},
				"tool_output_schema": output_schema or {"type": "object", "properties": {}},
				"eligible": eligible,
				"ineligible_reasons": problems,
				"pinned_fingerprint": PinnedVersion.pin(defn).fingerprint if eligible else None,
			}
		)

	return results


@frappe.whitelist(methods=["POST"])
def update_flow_tool_config(
	flow_id: str,
	expose_as_tool: int | bool = 0,
	tool_name: str | None = None,
	tool_description: str | None = None,
	tool_input_schema: str | dict | None = None,
	tool_output_schema: str | dict | None = None,
	tool_execution_mode: str | None = None,
) -> dict:
	"""Configure tool exposure metadata on a Flow Definition."""
	guard_flow(flow_id, "edit")
	if not frappe.has_permission("Flow Definition", "write", doc=flow_id):
		frappe.throw(_("Not permitted"), frappe.PermissionError)

	doc = frappe.get_doc("Flow Definition", flow_id)
	doc.check_permission("write")

	doc.expose_as_tool = 1 if (expose_as_tool in (1, True, "1", "true", "True")) else 0
	if tool_name is not None:
		doc.tool_name = tool_name
	if tool_description is not None:
		doc.tool_description = tool_description
	if tool_execution_mode is not None:
		doc.tool_execution_mode = tool_execution_mode
	if tool_input_schema is not None:
		doc.tool_input_schema = _serialize_schema(tool_input_schema)
	if tool_output_schema is not None:
		doc.tool_output_schema = _serialize_schema(tool_output_schema)

	doc.save()

	return {
		"name": doc.name,
		"flow_id": doc.flow_id,
		"expose_as_tool": bool(doc.expose_as_tool),
		"tool_name": doc.tool_name or doc.flow_id,
		"full_tool_name": flow_tool_name(doc.tool_name or doc.flow_id),
		"tool_description": doc.tool_description or "",
		"tool_execution_mode": doc.tool_execution_mode or "sync",
		"tool_input_schema": _parse_json(doc.tool_input_schema) or {"type": "object", "properties": {}},
		"tool_output_schema": _parse_json(doc.tool_output_schema) or {"type": "object", "properties": {}},
	}
