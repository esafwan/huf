# Copyright (c) 2026, Tridz Technologies Pvt Ltd and contributors
# For license information, please see license.txt

"""Validation helpers for Flow-targeted Agent Procedure Binding documents (T4.1b)."""

from __future__ import annotations

import json

import frappe
from frappe import _

from huf.ai.flow.app_scope.api_guards import guard_flow
from huf.ai.flow.tool_exposure.eligibility import (
	VALID_EXECUTION_MODES,
	check_flow_tool_eligibility,
)
from huf.ai.graph.executor import PinnedVersion


def validate_flow_binding(doc) -> None:
	"""Validate an AgentProcedureBinding row where ``target_type == 'Flow'``."""
	doc.procedure = None
	doc.procedure_id = None
	doc.version = None

	if not doc.flow_definition:
		frappe.throw(_("Flow Definition is required when Target Type is Flow."))

	guard_flow(doc.flow_definition, "edit")

	flow = frappe.db.get_value(
		"Flow Definition",
		doc.flow_definition,
		[
			"name",
			"flow_id",
			"flow_name",
			"status",
			"owner_app",
			"expose_as_tool",
			"tool_name",
			"tool_execution_mode",
			"definition_json",
		],
		as_dict=True,
	)
	if not flow:
		frappe.throw(_("Flow Definition {0} does not exist.").format(doc.flow_definition))

	if not flow.get("expose_as_tool"):
		frappe.throw(
			_("Flow Definition {0} is not enabled for tool exposure (expose_as_tool).").format(
				doc.flow_definition
			),
			title=_("Flow Not Exposed as Tool"),
		)

	problems = check_flow_tool_eligibility(flow)
	if problems:
		frappe.throw(
			_("Flow Definition {0} is not eligible to be bound as a tool: {1}").format(
				doc.flow_definition, "; ".join(problems)
			),
			title=_("Ineligible Flow Binding"),
		)

	raw_defn = flow.get("definition_json")
	defn = json.loads(raw_defn) if isinstance(raw_defn, str) else (raw_defn or {})
	if doc.is_new() or not doc.pinned_fingerprint or doc.has_value_changed("flow_definition"):
		doc.pinned_fingerprint = PinnedVersion.pin(defn).fingerprint

	contract = doc.execution_contract or flow.get("tool_execution_mode") or "sync"
	if contract not in VALID_EXECUTION_MODES:
		frappe.throw(
			_("Invalid Execution Contract '{0}'. Must be one of: {1}.").format(
				contract, ", ".join(VALID_EXECUTION_MODES)
			),
			title=_("Invalid Execution Contract"),
		)
	doc.execution_contract = contract

	guard_single_enabled_per_flow(doc)


def guard_single_enabled_per_flow(doc) -> None:
	"""At most one *enabled* binding per (agent, flow_definition) at a time."""
	if not doc.enabled or not doc.agent or not doc.flow_definition:
		return

	other = frappe.db.exists(
		"Agent Procedure Binding",
		{
			"agent": doc.agent,
			"target_type": "Flow",
			"flow_definition": doc.flow_definition,
			"enabled": 1,
			"name": ("!=", doc.name or ""),
		},
	)
	if other:
		frappe.throw(
			_(
				"Agent {0} already has an enabled binding ({1}) for flow {2}. "
				"Disable or update that binding instead of enabling a second one."
			).format(doc.agent, other, doc.flow_definition),
			title=_("Duplicate Enabled Flow Binding"),
		)
