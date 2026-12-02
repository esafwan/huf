# Copyright (c) 2026, Tridz Technologies Pvt Ltd and contributors
# For license information, please see license.txt

"""Unit tests for BoundFlow resolution, invocation, and lazy discovery (T4.2a/T4.2b)."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest import mock

import frappe

from huf.ai.graph.executor import PinnedVersion
from huf.ai.flow.tool_exposure.flow_binding import (
	BoundFlow,
	get_bound_flows_for_agent,
	invoke_bound_flow,
)
from huf.ai.graph.procedure_binding import build_procedure_binding_tools


def _manual_defn(with_contract_schema: bool = False):
	defn = {
		"schema_version": "1.0.0",
		"entry": "step_1",
		"nodes": [
			{"id": "step_1", "type": "transform", "config": {}, "next": "out_1"},
			{"id": "out_1", "type": "output", "config": {}},
		],
	}
	if with_contract_schema:
		defn["contract"] = {
			"input_schema": {
				"type": "object",
				"properties": {"order_id": {"type": "string"}},
				"required": ["order_id"],
			}
		}
	return defn


def _bound_flow(**overrides) -> BoundFlow:
	defn = _manual_defn(with_contract_schema=True)
	base = {
		"binding_name": "AGPB-00010",
		"agent": "Agent-1",
		"flow_definition": "order-lookup",
		"flow_id": "order-lookup",
		"flow_name": "Order Lookup",
		"tool_name": "flow__order-lookup",
		"tool_description": "Look up an order",
		"input_schema": defn["contract"]["input_schema"],
		"output_schema": {"type": "object", "properties": {}},
		"pinned_fingerprint": PinnedVersion.pin(defn).fingerprint,
		"execution_contract": "sync",
		"live_send": False,
		"priority": 5,
		"fallback_enabled": False,
	}
	base.update(overrides)
	return BoundFlow(**base)


class TestGetBoundFlowsForAgent(unittest.TestCase):
	def test_resolves_eligible_flow_and_reuses_contract_schema(self):
		defn = _manual_defn(with_contract_schema=True)
		bindings = [
			frappe._dict(
				{
					"name": "AGPB-00010",
					"flow_definition": "order-lookup",
					"pinned_fingerprint": PinnedVersion.pin(defn).fingerprint,
					"execution_contract": "sync",
					"priority": 5,
					"fallback_enabled": 0,
				}
			)
		]
		# Note: frappe._dict in stub is a MagicMock, so use plain dict for row
		flow_row = {
			"name": "order-lookup",
			"flow_id": "order-lookup",
			"flow_name": "Order Lookup",
			"status": "Active",
			"owner_app": None,
			"live_send": 1,
			"expose_as_tool": 1,
			"tool_name": "order_lookup",
			"tool_description": "Look up order",
			"tool_input_schema": None,
			"tool_output_schema": None,
			"tool_execution_mode": "sync",
			"definition_json": json.dumps(defn),
		}
		binding_row = SimpleNamespace(
			name="AGPB-00010",
			flow_definition="order-lookup",
			pinned_fingerprint=PinnedVersion.pin(defn).fingerprint,
			execution_contract="sync",
			priority=5,
			fallback_enabled=0,
			get=lambda k, d=None: {
				"flow_definition": "order-lookup",
				"pinned_fingerprint": PinnedVersion.pin(defn).fingerprint,
				"execution_contract": "sync",
				"fallback_enabled": 0,
			}.get(k, d),
		)
		with (
			mock.patch.object(frappe, "get_all", return_value=[binding_row]),
			mock.patch.object(frappe.db, "get_value", return_value=flow_row),
		):
			flows = get_bound_flows_for_agent("Agent-1")

		self.assertEqual(len(flows), 1)
		self.assertEqual(flows[0].tool_name, "flow__order_lookup")
		self.assertEqual(flows[0].input_schema["required"], ["order_id"])
		self.assertTrue(flows[0].live_send)


class TestInvokeBoundFlow(unittest.TestCase):
	def setUp(self):
		frappe.flags.huf_flow_tool_depth = 0
		frappe.flags.huf_flow_tool_ancestry = []

	def test_stale_pin_fails_closed(self):
		bound = _bound_flow(pinned_fingerprint="old-fingerprint")
		defn = _manual_defn(with_contract_schema=True)
		flow_row = {
			"name": "order-lookup",
			"status": "Active",
			"owner_app": None,
			"live_send": 0,
			"expose_as_tool": 1,
			"definition_json": json.dumps(defn),
		}
		with (
			mock.patch("huf.ai.flow.tool_exposure.flow_binding.guard_flow"),
			mock.patch.object(frappe, "has_permission", return_value=True),
			mock.patch("huf.ai.flow.tool_exposure.flow_binding.require_flow_read"),
			mock.patch.object(frappe.db, "get_value", return_value=flow_row),
		):
			res = invoke_bound_flow(bound, {"order_id": "SO-1"})
		self.assertFalse(res["ok"])
		self.assertEqual(res["status"], "stale_pin")

	def test_invalid_input_fails_closed(self):
		bound = _bound_flow()
		defn = _manual_defn(with_contract_schema=True)
		flow_row = {
			"name": "order-lookup",
			"status": "Active",
			"owner_app": None,
			"live_send": 0,
			"expose_as_tool": 1,
			"definition_json": json.dumps(defn),
		}
		with (
			mock.patch("huf.ai.flow.tool_exposure.flow_binding.guard_flow"),
			mock.patch.object(frappe, "has_permission", return_value=True),
			mock.patch("huf.ai.flow.tool_exposure.flow_binding.require_flow_read"),
			mock.patch.object(frappe.db, "get_value", return_value=flow_row),
		):
			res = invoke_bound_flow(bound, {})  # missing required order_id
		self.assertFalse(res["ok"])
		self.assertEqual(res["status"], "invalid_input")

	def test_recursion_limit_fails_closed(self):
		frappe.flags.huf_flow_tool_depth = 3
		res = invoke_bound_flow(_bound_flow(), {"order_id": "SO-1"})
		self.assertFalse(res["ok"])
		self.assertEqual(res["status"], "recursion_limit")

	def test_permission_denied_fails_closed(self):
		perm_cls = getattr(frappe, "PermissionError", None)
		perm_exc = (
			perm_cls("No")
			if isinstance(perm_cls, type) and issubclass(perm_cls, BaseException)
			else PermissionError("No")
		)
		with mock.patch("huf.ai.flow.tool_exposure.flow_binding.guard_flow", side_effect=perm_exc):
			res = invoke_bound_flow(_bound_flow(), {"order_id": "SO-1"})
		self.assertFalse(res["ok"])
		self.assertEqual(res["status"], "permission_denied")

	def test_sync_invocation_extracts_output_and_respects_live_send(self):
		bound = _bound_flow(execution_contract="sync")
		defn = _manual_defn(with_contract_schema=True)
		flow_row = {
			"name": "order-lookup",
			"status": "Active",
			"owner_app": None,
			"live_send": 1,
			"expose_as_tool": 1,
			"definition_json": json.dumps(defn),
		}
		fake_run = mock.MagicMock()
		fake_run.name = "AFR-0001"
		fake_run.status = "Completed"
		fake_run.current_node_id = "out_1"
		fake_run.context_json = json.dumps({"nodes": {"out_1": {"output": {"total": 42}}}})

		fake_engine = SimpleNamespace(
			create_flow_run=mock.MagicMock(return_value=fake_run),
			run_flow=mock.MagicMock(),
		)
		with (
			mock.patch("huf.ai.flow.tool_exposure.flow_binding.guard_flow"),
			mock.patch.object(frappe, "has_permission", return_value=True),
			mock.patch("huf.ai.flow.tool_exposure.flow_binding.require_flow_read"),
			mock.patch.object(frappe.db, "get_value", return_value=flow_row),
			mock.patch.dict("sys.modules", {"huf.ai.flow.engine": fake_engine}),
		):
			res = invoke_bound_flow(bound, {"order_id": "SO-1"})

		self.assertTrue(res["ok"])
		self.assertEqual(res["status"], "Completed")
		self.assertEqual(res["run"], "AFR-0001")
		self.assertEqual(res["output"], {"total": 42})
		fake_engine.create_flow_run.assert_called_once()
		self.assertEqual(fake_engine.create_flow_run.call_args.kwargs["mode"], "real")
		fake_engine.run_flow.assert_called_once_with("AFR-0001")

	def test_async_handle_enqueues_and_returns_handle(self):
		bound = _bound_flow(execution_contract="async_handle")
		defn = _manual_defn(with_contract_schema=True)
		flow_row = {
			"name": "order-lookup",
			"status": "Active",
			"owner_app": None,
			"live_send": 0,
			"expose_as_tool": 1,
			"definition_json": json.dumps(defn),
		}
		fake_run = mock.MagicMock()
		fake_run.name = "AFR-0002"

		fake_engine = SimpleNamespace(
			create_flow_run=mock.MagicMock(return_value=fake_run),
			run_flow=mock.MagicMock(),
		)
		with (
			mock.patch("huf.ai.flow.tool_exposure.flow_binding.guard_flow"),
			mock.patch.object(frappe, "has_permission", return_value=True),
			mock.patch("huf.ai.flow.tool_exposure.flow_binding.require_flow_read"),
			mock.patch.object(frappe.db, "get_value", return_value=flow_row),
			mock.patch.dict("sys.modules", {"huf.ai.flow.engine": fake_engine}),
			mock.patch.object(frappe.db, "commit") as mock_commit,
			mock.patch.object(frappe, "enqueue") as mock_enqueue,
		):
			res = invoke_bound_flow(bound, {"order_id": "SO-1"})

		self.assertTrue(res["ok"])
		self.assertEqual(res["status"], "Queued")
		self.assertEqual(res["output"], {"async": True, "flow_run_id": "AFR-0002"})
		mock_commit.assert_called_once()
		mock_enqueue.assert_called_once_with(
			"huf.ai.flow.engine.run_flow",
			queue="default",
			flow_run_name="AFR-0002",
		)


class TestLazyDiscoveryFlows(unittest.TestCase):
	def test_lazy_discovery_lists_describes_searches_and_loads_flows(self):
		import sys
		sys.modules.setdefault("frappe.utils", mock.MagicMock())
		sys.modules.setdefault(
			"huf.ai.capability_discovery.actions",
			SimpleNamespace(search_app_actions=lambda *a, **kw: []),
		)
		from huf.ai.tools.lazy_discovery import (
			FLOW_GROUP_NAME,
			handle_describe_tool_group,
			handle_list_tool_groups,
			handle_load_tools,
			handle_search_tools,
		)

		agent = SimpleNamespace(name="Agent-1")
		bound = _bound_flow()
		with (
			mock.patch("huf.ai.tools.lazy_discovery._resolve_agent_doc", return_value=agent),
			mock.patch("huf.ai.tools.lazy_discovery.PermissionAwareToolRegistry.get_allowed_tools", return_value=[]),
			mock.patch("huf.ai.tools.lazy_discovery._bound_procedures", return_value=[]),
			mock.patch("huf.ai.tools.lazy_discovery._bound_flows", return_value=[bound]),
		):
			groups = json.loads(handle_list_tool_groups(agent_name="Agent-1"))
			self.assertEqual(len(groups), 1)
			self.assertEqual(groups[0]["service"], FLOW_GROUP_NAME)

			described = json.loads(handle_describe_tool_group(FLOW_GROUP_NAME, agent_name="Agent-1"))
			self.assertEqual(described[0]["tool_name"], "flow__order-lookup")

			searched = json.loads(handle_search_tools("order", agent_name="Agent-1"))
			self.assertEqual(searched[0]["tool_name"], "flow__order-lookup")

			loaded = json.loads(handle_load_tools(["flow__order-lookup"], agent_name="Agent-1"))
			self.assertEqual(loaded["accepted"][0]["tool_name"], "flow__order-lookup")
			self.assertEqual(loaded["rejected"], [])

	def test_build_procedure_binding_tools_empty_when_none(self):
		agent = SimpleNamespace(name="Agent-1")
		with (
			mock.patch("huf.ai.graph.procedure_binding.get_bound_procedures_for_agent", return_value=[]),
			mock.patch("huf.ai.flow.tool_exposure.flow_binding.get_bound_flows_for_agent", return_value=[]),
		):
			self.assertEqual(build_procedure_binding_tools(agent), [])


if __name__ == "__main__":
	unittest.main()
