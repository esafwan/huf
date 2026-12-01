# Copyright (c) 2026, Tridz Technologies Pvt Ltd and contributors
# For license information, please see license.txt

"""Unit tests for Flow-as-Tool whitelisted APIs (T4.3)."""

from __future__ import annotations

import ast
import importlib
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import frappe

# Under pytest_frappe_stub, frappe.whitelist is a MagicMock unless we give it a passthrough decorator.
if isinstance(getattr(frappe, "whitelist", None), mock.MagicMock):
	frappe.whitelist = lambda *a, **kw: (lambda f: f)

import huf.ai.flow.tool_exposure.api as tool_exposure_api

importlib.reload(tool_exposure_api)
list_tool_eligible_flows = tool_exposure_api.list_tool_eligible_flows
update_flow_tool_config = tool_exposure_api.update_flow_tool_config


def _manual_defn():
	return {
		"schema_version": "1.0.0",
		"entry": "step_1",
		"nodes": [
			{"id": "step_1", "type": "transform", "config": {}, "next": "out_1"},
			{"id": "out_1", "type": "output", "config": {}},
		],
	}


class TestToolExposureApi(unittest.TestCase):
	def test_guards_are_first_statements(self):
		api_path = Path(__file__).resolve().parents[1] / "api.py"
		tree = ast.parse(api_path.read_text(encoding="utf-8"))
		funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
		for fn_name, expected_guard in (
			("list_tool_eligible_flows", "guard_huf_read"),
			("update_flow_tool_config", "guard_flow"),
		):
			func_def = funcs[fn_name]
			stmts = func_def.body
			if isinstance(stmts[0], ast.Expr) and isinstance(stmts[0].value, ast.Constant):
				first_stmt = stmts[1]
			else:
				first_stmt = stmts[0]
			self.assertIsInstance(first_stmt, ast.Expr)
			self.assertIsInstance(first_stmt.value, ast.Call)
			self.assertEqual(first_stmt.value.func.id, expected_guard)

	def test_list_tool_eligible_flows_filters_ineligible_and_app_owned(self):
		rows = [
			{
				"name": "eligible-flow",
				"flow_id": "eligible-flow",
				"flow_name": "Eligible Flow",
				"description": "Works",
				"status": "Active",
				"owner_app": None,
				"expose_as_tool": 1,
				"tool_name": "eligible_flow",
				"tool_description": "Runs eligible flow",
				"tool_input_schema": None,
				"tool_output_schema": None,
				"tool_execution_mode": "sync",
				"definition_json": json.dumps(_manual_defn()),
			},
			{
				"name": "app-flow",
				"flow_id": "app-flow",
				"flow_name": "App Flow",
				"status": "Active",
				"owner_app": "erpnext",
				"expose_as_tool": 0,
				"definition_json": json.dumps(_manual_defn()),
			},
		]
		with (
			mock.patch("huf.ai.flow.tool_exposure.api.guard_huf_read"),
			mock.patch.object(frappe, "has_permission", return_value=True),
			mock.patch.object(frappe, "get_list", return_value=rows),
		):
			res = list_tool_eligible_flows()

		self.assertEqual(len(res), 1)
		self.assertEqual(res[0]["flow_id"], "eligible-flow")
		self.assertEqual(res[0]["full_tool_name"], "flow__eligible_flow")
		self.assertTrue(res[0]["eligible"])
		self.assertTrue(res[0]["pinned_fingerprint"])

	def test_update_flow_tool_config_updates_and_saves(self):
		doc = SimpleNamespace(
			name="my-flow",
			flow_id="my-flow",
			expose_as_tool=0,
			tool_name=None,
			tool_description=None,
			tool_execution_mode="sync",
			tool_input_schema=None,
			tool_output_schema=None,
			check_permission=mock.MagicMock(),
			save=mock.MagicMock(),
		)
		with (
			mock.patch("huf.ai.flow.tool_exposure.api.guard_flow"),
			mock.patch.object(frappe, "has_permission", return_value=True),
			mock.patch.object(frappe, "get_doc", return_value=doc),
		):
			res = update_flow_tool_config(
				flow_id="my-flow",
				expose_as_tool=1,
				tool_name="my_tool",
				tool_description="Desc",
				tool_execution_mode="async_handle",
			)

		doc.check_permission.assert_called_once_with("write")
		doc.save.assert_called_once()
		self.assertTrue(res["expose_as_tool"])
		self.assertEqual(res["full_tool_name"], "flow__my_tool")
		self.assertEqual(res["tool_execution_mode"], "async_handle")


if __name__ == "__main__":
	unittest.main()
