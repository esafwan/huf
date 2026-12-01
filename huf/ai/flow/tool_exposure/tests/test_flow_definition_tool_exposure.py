# Copyright (c) 2026, Tridz Technologies Pvt Ltd and contributors
# For license information, please see license.txt

"""Unit tests for Flow Definition tool exposure eligibility and validation (T4.1a)."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest import mock

import frappe

from huf.ai.flow.tool_exposure.eligibility import (
	DISALLOWED_FLOW_TOOL_NODE_TYPES,
	check_flow_tool_eligibility,
	flow_tool_name,
	sanitize_flow_tool_slug,
	validate_flow_tool_exposure,
	validate_tool_name,
	validate_tool_schema,
)


def _manual_defn(extra_nodes=None):
	nodes = [
		{"id": "step_1", "type": "transform", "config": {}, "next": "out_1"},
		{"id": "out_1", "type": "output", "config": {}},
	]
	if extra_nodes:
		nodes = list(extra_nodes) + nodes
	return {
		"schema_version": "1.0.0",
		"entry": "step_1",
		"nodes": nodes,
	}


def _flow_doc(**overrides):
	base = {
		"name": "my-flow",
		"flow_id": "my-flow",
		"status": "Active",
		"owner_app": None,
		"expose_as_tool": 1,
		"tool_name": None,
		"tool_description": "Runs my flow",
		"tool_execution_mode": "sync",
		"tool_input_schema": json.dumps({"type": "object", "properties": {"x": {"type": "string"}}}),
		"tool_output_schema": None,
		"definition_json": json.dumps(_manual_defn()),
	}
	base.update(overrides)
	return SimpleNamespace(**base)


class TestFlowToolEligibility(unittest.TestCase):
	def test_eligible_active_manual_deterministic_flow(self):
		doc = _flow_doc()
		self.assertEqual(check_flow_tool_eligibility(doc), [])

	def test_rejects_app_owned_flow(self):
		doc = _flow_doc(owner_app="erpnext")
		problems = check_flow_tool_eligibility(doc)
		self.assertTrue(any("App-owned" in p for p in problems))

	def test_rejects_non_active_flow(self):
		doc = _flow_doc(status="Draft")
		problems = check_flow_tool_eligibility(doc)
		self.assertTrue(any("Active" in p for p in problems))

	def test_rejects_webhook_only_flow(self):
		defn = {
			"schema_version": "1.0.0",
			"entry": "trig_1",
			"nodes": [
				{"id": "trig_1", "type": "trigger.webhook", "config": {}, "next": "out_1"},
				{"id": "out_1", "type": "output", "config": {}},
			],
		}
		doc = _flow_doc(definition_json=json.dumps(defn))
		problems = check_flow_tool_eligibility(doc)
		self.assertTrue(any("Manual" in p for p in problems))

	def test_rejects_disallowed_node_types(self):
		for bad_type in sorted(DISALLOWED_FLOW_TOOL_NODE_TYPES):
			defn = {
				"schema_version": "1.0.0",
				"entry": "step_1",
				"nodes": [
					{"id": "step_1", "type": "transform", "config": {}, "next": "bad_1"},
					{"id": "bad_1", "type": bad_type, "config": {}, "next": "out_1"},
					{"id": "out_1", "type": "output", "config": {}},
				],
			}
			doc = _flow_doc(definition_json=json.dumps(defn))
			problems = check_flow_tool_eligibility(doc)
			self.assertTrue(
				any(bad_type in p for p in problems),
				f"Expected {bad_type} to be rejected, got {problems}",
			)


class TestFlowToolNamingAndSchema(unittest.TestCase):
	def test_slug_and_prefix_bounded_to_64_chars(self):
		long_name = "a" * 100
		slug = sanitize_flow_tool_slug(long_name)
		self.assertEqual(len(slug), 58)
		full = flow_tool_name(long_name)
		self.assertEqual(len(full), 64)
		self.assertTrue(full.startswith("flow__"))

	def test_rejects_reserved_or_procedure_collisions(self):
		for bad in ("procedure__foo", "run_flow", "get_flow_run"):
			with self.assertRaises(ValueError):
				validate_tool_name(bad)

	def test_validate_tool_schema_requires_object_and_bounds(self):
		self.assertEqual(validate_tool_schema(None), {"type": "object", "properties": {}})
		with self.assertRaises(ValueError):
			validate_tool_schema('{"type": "array"}')
		with self.assertRaises(ValueError):
			validate_tool_schema("{not valid json")
		too_many = {"type": "object", "properties": {f"p{i}": {"type": "string"} for i in range(40)}}
		with self.assertRaises(ValueError):
			validate_tool_schema(too_many)

	def test_validate_flow_tool_exposure_skips_when_disabled(self):
		doc = _flow_doc(expose_as_tool=0, status="Draft", owner_app="erpnext")
		validate_flow_tool_exposure(doc)  # should not throw

	def test_validate_flow_tool_exposure_normalizes_tool_name(self):
		doc = _flow_doc(tool_name=None, flow_id="order.summary")
		with mock.patch.object(frappe.db, "exists", return_value=None):
			validate_flow_tool_exposure(doc)
		self.assertEqual(doc.tool_name, "order_summary")


if __name__ == "__main__":
	unittest.main()
