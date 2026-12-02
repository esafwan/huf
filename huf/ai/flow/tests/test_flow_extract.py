# Copyright (c) 2026, Tridz Technologies Pvt Ltd
# For license information, please see license.txt

"""Unit tests for ``llm.extract`` schema, validator, and executor."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

if "frappe" not in sys.modules:
	sys.modules["frappe"] = MagicMock()
for _mod_name in (
	"frappe.utils",
	"frappe.desk",
	"frappe.desk.doctype",
	"frappe.desk.doctype.notification_log",
	"frappe.desk.doctype.notification_log.notification_log",
	"frappe.desk.doctype.notification_settings",
	"frappe.desk.doctype.notification_settings.notification_settings",
):
	if _mod_name not in sys.modules:
		sys.modules[_mod_name] = MagicMock()
if isinstance(sys.modules.get("frappe"), MagicMock):
	sys.modules["frappe"].whitelist = lambda *a, **k: (lambda f: f)

import jsonschema  # noqa: E402

from huf.ai.flow import engine as flow_engine  # noqa: E402
from huf.ai.flow.extract import node as extract_node  # noqa: E402
from huf.ai.graph.validator import FLOW_NODE_TYPES, FLOW_ONLY_NODE_TYPES  # noqa: E402

_SCHEMA_PATH = Path(__file__).resolve().parents[2] / "graph" / "graph_ir.schema.json"


class _FakeRun:
	def __init__(self, inputs=None):
		self.context_json = json.dumps(inputs or {})
		self.pinned_definition = None


class TestLlmExtractSchemaAndValidator(unittest.TestCase):
	def test_node_type_in_flow_allow_list(self):
		self.assertIn("llm.extract", FLOW_ONLY_NODE_TYPES)
		self.assertIn("llm.extract", FLOW_NODE_TYPES)
		self.assertIn("llm.extract", flow_engine._NODE_EXECUTORS)

	def test_schema_accepts_fields_and_rejects_both_or_neither(self):
		schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
		flow_node_schema = {"$schema": schema["$schema"], "$ref": "#/$defs/FlowNode", "$defs": schema["$defs"]}
		valid_fields = {
			"id": "n1",
			"type": "llm.extract",
			"name": "Extract",
			"config": {
				"text": {"$from": "input.body"},
				"fields": [{"name": "order_id", "type": "string", "required": True}],
			},
		}
		jsonschema.validate(instance=valid_fields, schema=flow_node_schema)

		both = {
			"id": "n1",
			"type": "llm.extract",
			"name": "Extract",
			"config": {
				"text": "hello",
				"fields": [{"name": "a", "type": "string"}],
				"schema": {"type": "object", "properties": {"a": {"type": "string"}}},
			},
		}
		with self.assertRaises(jsonschema.ValidationError):
			jsonschema.validate(instance=both, schema=flow_node_schema)

		neither = {"id": "n1", "type": "llm.extract", "name": "Extract", "config": {"text": "hello"}}
		with self.assertRaises(jsonschema.ValidationError):
			jsonschema.validate(instance=neither, schema=flow_node_schema)


class TestLlmExtractExecutor(unittest.TestCase):
	def test_extracts_fields_and_returns_direct_dict_output(self):
		captured = {}

		def _fake_complete(**kwargs):
			captured.update(kwargs)
			return {
				"ok": True,
				"response": '{"order_id": "ORD-42", "amount": 99.5}',
				"input_tokens": 20,
				"output_tokens": 10,
				"cost": 0.001,
			}

		run = _FakeRun(inputs={"body": "Order ORD-42 total $99.50"})
		cfg = {
			"text": {"$from": "input.body"},
			"instructions": "Extract order details",
			"fields": [
				{"name": "order_id", "type": "string", "required": True},
				{"name": "amount", "type": "number", "required": True},
			],
		}
		with (
			patch.object(flow_engine, "resolve_router_model", return_value=("OpenAI", "gpt-4o-mini")),
			patch.object(extract_node, "complete_structured_json", side_effect=_fake_complete),
		):
			res = flow_engine._exec_llm_extract(run, {"id": "ex1", "type": "llm.extract"}, cfg, {})

		self.assertEqual(res["status"], "success")
		self.assertEqual(res["output"], {"order_id": "ORD-42", "amount": 99.5})
		self.assertEqual(res["extra"]["model"], "gpt-4o-mini")
		self.assertEqual(res["extra"]["provider"], "OpenAI")
		self.assertEqual(captured["messages"][0]["role"], "system")
		self.assertIn("Extract order details", captured["messages"][0]["content"])
		self.assertEqual(captured["messages"][1], {"role": "user", "content": "Order ORD-42 total $99.50"})

	def test_strips_markdown_fences_and_validates_schema(self):
		fenced = '```json\n{"customer": "Ada"}\n```'
		with (
			patch.object(flow_engine, "resolve_router_model", return_value=("OpenAI", "gpt-4o-mini")),
			patch.object(
				extract_node,
				"complete_structured_json",
				return_value={"ok": True, "response": fenced, "input_tokens": 5, "output_tokens": 5, "cost": 0.0},
			),
		):
			res = flow_engine._exec_llm_extract(
				_FakeRun(),
				{"id": "ex1"},
				{
					"text": "Customer is Ada",
					"schema": {
						"type": "object",
						"required": ["customer"],
						"properties": {"customer": {"type": "string"}},
					},
				},
				{},
			)
		self.assertEqual(res["status"], "success")
		self.assertEqual(res["output"], {"customer": "Ada"})

	def test_empty_and_oversized_text_fail_closed(self):
		empty_res = flow_engine._exec_llm_extract(
			_FakeRun(),
			{"id": "ex1"},
			{"text": "   ", "fields": [{"name": "a", "type": "string"}]},
			{},
		)
		self.assertEqual(empty_res["status"], "failed")
		self.assertEqual(empty_res["reason_code"], "empty_input")

		big_res = flow_engine._exec_llm_extract(
			_FakeRun(),
			{"id": "ex1"},
			{"text": "x" * (extract_node.MAX_EXTRACT_TEXT_CHARS + 1), "fields": [{"name": "a", "type": "string"}]},
			{},
		)
		self.assertEqual(big_res["status"], "failed")
		self.assertEqual(big_res["reason_code"], "input_too_large")

	def test_empty_response_and_schema_mismatch_fail(self):
		with (
			patch.object(flow_engine, "resolve_router_model", return_value=("OpenAI", "gpt-4o-mini")),
			patch.object(
				extract_node,
				"complete_structured_json",
				return_value={"ok": True, "response": "   ", "input_tokens": 1, "output_tokens": 0, "cost": 0.0},
			),
		):
			res = flow_engine._exec_llm_extract(
				_FakeRun(),
				{"id": "ex1"},
				{"text": "hi", "fields": [{"name": "a", "type": "string"}]},
				{},
			)
		self.assertEqual(res["status"], "failed")
		self.assertEqual(res["reason_code"], "extract_parse_error")

		with (
			patch.object(flow_engine, "resolve_router_model", return_value=("OpenAI", "gpt-4o-mini")),
			patch.object(
				extract_node,
				"complete_structured_json",
				return_value={"ok": True, "response": '{"a": 123}', "input_tokens": 1, "output_tokens": 1, "cost": 0.0},
			),
		):
			res2 = flow_engine._exec_llm_extract(
				_FakeRun(),
				{"id": "ex1"},
				{"text": "hi", "fields": [{"name": "a", "type": "string"}]},
				{},
			)
		self.assertEqual(res2["status"], "failed")
		self.assertEqual(res2["reason_code"], "extract_validation_error")

	def test_invalid_raw_schema_fails_before_llm_and_non_dict_json_fails_parse(self):
		with patch.object(extract_node, "complete_structured_json") as mock_complete:
			bad_schema_res = flow_engine._exec_llm_extract(
				_FakeRun(),
				{"id": "ex1"},
				{"text": "hi", "schema": {"type": "not_a_json_schema_type"}},
				{},
			)
		self.assertEqual(bad_schema_res["status"], "failed")
		self.assertEqual(bad_schema_res["reason_code"], "invalid_config")
		mock_complete.assert_not_called()

		with (
			patch.object(flow_engine, "resolve_router_model", return_value=("OpenAI", "gpt-4o-mini")),
			patch.object(
				extract_node,
				"complete_structured_json",
				return_value={"ok": True, "response": "[1, 2, 3]", "input_tokens": 1, "output_tokens": 1, "cost": 0.0},
			),
		):
			arr_res = flow_engine._exec_llm_extract(
				_FakeRun(),
				{"id": "ex1"},
				{"text": "hi", "fields": [{"name": "a", "type": "string"}]},
				{},
			)
		self.assertEqual(arr_res["status"], "failed")
		self.assertEqual(arr_res["reason_code"], "extract_parse_error")

	def test_empty_fields_with_raw_schema_allowed_and_unresolvable_ref_fails_closed(self):
		with (
			patch.object(flow_engine, "resolve_router_model", return_value=("OpenAI", "gpt-4o-mini")),
			patch.object(
				extract_node,
				"complete_structured_json",
				return_value={"ok": True, "response": '{"a": "ok"}', "input_tokens": 1, "output_tokens": 1, "cost": 0.0},
			),
		):
			res = flow_engine._exec_llm_extract(
				_FakeRun(),
				{"id": "ex1"},
				{
					"text": "hi",
					"fields": [],
					"schema": {"type": "object", "properties": {"a": {"type": "string"}}},
				},
				{},
			)
		self.assertEqual(res["status"], "success")
		self.assertEqual(res["output"], {"a": "ok"})

		with (
			patch.object(flow_engine, "resolve_router_model", return_value=("OpenAI", "gpt-4o-mini")),
			patch.object(
				extract_node,
				"complete_structured_json",
				return_value={"ok": True, "response": '{"a": "ok"}', "input_tokens": 1, "output_tokens": 1, "cost": 0.0},
			),
		):
			bad_ref_res = flow_engine._exec_llm_extract(
				_FakeRun(),
				{"id": "ex1"},
				{"text": "hi", "schema": {"$ref": "#/$defs/Missing"}},
				{},
			)
		self.assertEqual(bad_ref_res["status"], "failed")
		self.assertEqual(bad_ref_res["reason_code"], "invalid_config")


if __name__ == "__main__":
	unittest.main()
