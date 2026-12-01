# Copyright (c) 2026, Tridz Technologies Pvt Ltd and contributors
# For license information, please see license.txt

"""Unit tests for Flow-targeted Agent Procedure Binding validation (T4.1b)."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest import mock

import frappe

from huf.ai.flow.tool_exposure.binding_validation import (
	guard_single_enabled_per_flow,
	validate_flow_binding,
)
from huf.ai.graph.executor import PinnedVersion


def _manual_defn():
	return {
		"schema_version": "1.0.0",
		"entry": "step_1",
		"nodes": [
			{"id": "step_1", "type": "transform", "config": {}, "next": "out_1"},
			{"id": "out_1", "type": "output", "config": {}},
		],
	}


def _binding_doc(**overrides):
	base = {
		"name": "AGPB-00001",
		"agent": "Agent-1",
		"target_type": "Flow",
		"procedure": "proc-1",
		"procedure_id": "proc",
		"version": 1,
		"flow_definition": "my-flow",
		"pinned_fingerprint": None,
		"execution_contract": None,
		"enabled": 1,
		"is_new": lambda: True,
		"has_value_changed": lambda field: False,
	}
	base.update(overrides)
	return SimpleNamespace(**base)


class TestAgentProcedureBindingFlow(unittest.TestCase):
	def test_valid_flow_binding_clears_procedure_and_pins_fingerprint(self):
		defn = _manual_defn()
		flow_row = {
			"name": "my-flow",
			"flow_id": "my-flow",
			"flow_name": "My Flow",
			"status": "Active",
			"owner_app": None,
			"expose_as_tool": 1,
			"tool_name": "my_flow",
			"tool_execution_mode": "async_handle",
			"definition_json": json.dumps(defn),
		}
		doc = _binding_doc()
		with (
			mock.patch("huf.ai.flow.tool_exposure.binding_validation.guard_flow"),
			mock.patch.object(frappe.db, "get_value", return_value=flow_row),
			mock.patch.object(frappe.db, "exists", return_value=None),
		):
			validate_flow_binding(doc)

		self.assertIsNone(doc.procedure)
		self.assertIsNone(doc.procedure_id)
		self.assertIsNone(doc.version)
		self.assertEqual(doc.pinned_fingerprint, PinnedVersion.pin(defn).fingerprint)
		self.assertEqual(doc.execution_contract, "async_handle")

	def test_rejects_flow_without_expose_as_tool(self):
		flow_row = {
			"name": "my-flow",
			"flow_id": "my-flow",
			"status": "Active",
			"owner_app": None,
			"expose_as_tool": 0,
			"definition_json": json.dumps(_manual_defn()),
		}
		doc = _binding_doc()
		with (
			mock.patch("huf.ai.flow.tool_exposure.binding_validation.guard_flow"),
			mock.patch.object(frappe.db, "get_value", return_value=flow_row),
			mock.patch.object(frappe, "throw", side_effect=Exception("ValidationError")) as mock_throw,
		):
			with self.assertRaises(Exception):
				validate_flow_binding(doc)
			mock_throw.assert_called_once()

	def test_guard_single_enabled_per_flow_throws_on_duplicate(self):
		doc = _binding_doc(enabled=1)
		with (
			mock.patch.object(frappe.db, "exists", return_value="AGPB-00002"),
			mock.patch.object(frappe, "throw", side_effect=Exception("Duplicate")) as mock_throw,
		):
			with self.assertRaises(Exception):
				guard_single_enabled_per_flow(doc)
			mock_throw.assert_called_once()


if __name__ == "__main__":
	unittest.main()
