"""Unit tests for Track 6: Test-mode Variable Inspector, Breakpoints & Step Rewind."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest import mock

import frappe

from huf.ai.flow.debug import api as debug_api
from huf.ai.flow.debug import breakpoints, inspector
from huf.ai.flow.support import step_keys


def _sample_graph():
	return {
		"nodes": [
			{"id": "trig_1", "type": "trigger.manual", "next": "step_a", "data": {"label": "Manual Trigger"}},
			{"id": "step_a", "type": "agent.run", "next": "step_b", "data": {"label": "Step A"}},
			{"id": "step_b", "type": "code.run", "next": "end_1", "data": {"label": "Step B"}},
			{"id": "end_1", "type": "end", "data": {"label": "End"}},
		],
	}


def _fake_run(
	*,
	name="RUN-TEST-1",
	flow_id="FLOW-1",
	run_mode="Test",
	status="Waiting Timer",
	current_node_id="step_a",
	context=None,
	waiting=None,
	graph=None,
):
	ctx = context or {}
	wait = waiting or {}
	doc = SimpleNamespace(
		name=name,
		flow_id=flow_id,
		flow_definition=flow_id,
		run_mode=run_mode,
		status=status,
		current_node_id=current_node_id,
		trigger_type="Manual",
		context_json=json.dumps(ctx),
		waiting=json.dumps(wait),
		pinned_definition=json.dumps({"graph": graph or _sample_graph()}),
		hop_count=2,
		last_error="",
		db_set=mock.MagicMock(),
		reload=mock.MagicMock(),
	)
	return doc


class TestBreakpoints(unittest.TestCase):
	def test_real_run_never_breaks_even_with_debug_context(self):
		run = _fake_run(
			run_mode="Real",
			status="Running",
			context={breakpoints.DEBUG_KEY: {"breakpoints": ["step_a"]}},
		)
		with mock.patch.object(frappe.db, "get_value", return_value="Real"):
			self.assertFalse(breakpoints.should_break(run, "step_a"))
			self.assertIsNone(breakpoints.maybe_park_breakpoint(run, {"id": "step_a"}))

	def test_test_run_parks_at_breakpoint_and_preserves_breakpoint_on_reentry(self):
		ctx = {breakpoints.DEBUG_KEY: {"breakpoints": ["step_a"]}}
		run = _fake_run(run_mode="Test", status="Running", context=ctx)
		with (
			mock.patch.object(frappe.db, "get_value", return_value="Test"),
			mock.patch.object(breakpoints.park, "is_reentry", return_value=None),
			mock.patch.object(breakpoints.park, "park_run", return_value="PAUSED") as park_mock,
		):
			out = breakpoints.maybe_park_breakpoint(run, {"id": "step_a"})
			self.assertEqual(out, "PAUSED")
			park_mock.assert_called_once()
			req = park_mock.call_args[0][2]
			self.assertEqual(req.reason, "breakpoint")
			self.assertIsNone(req.resume_at)

		# On re-entry, node proceeds without removing step_a from breakpoints (loops break again)
		with (
			mock.patch.object(frappe.db, "get_value", return_value="Test"),
			mock.patch.object(breakpoints.park, "is_reentry", return_value={"reason": "breakpoint", "woke": {"at": "x"}}),
		):
			self.assertIsNone(breakpoints.maybe_park_breakpoint(run, {"id": "step_a"}))
			self.assertIn("step_a", ctx[breakpoints.DEBUG_KEY]["breakpoints"])

	def test_prepare_debug_run_args_blocks_real_mode_and_validates_nodes(self):
		with self.assertRaises(frappe.ValidationError):
			breakpoints.prepare_debug_run_args("FLOW-1", "real", {}, breakpoints=["step_a"])
		with self.assertRaises(frappe.ValidationError):
			breakpoints.prepare_debug_run_args("FLOW-1", "real", {}, start_node_id="step_a")
		with self.assertRaises(frappe.ValidationError):
			breakpoints.prepare_debug_run_args("FLOW-1", "real", {}, initial_context={"foo": "bar"})

		with mock.patch.object(frappe.db, "get_value", return_value=json.dumps(_sample_graph())):
			with self.assertRaises(frappe.ValidationError):
				breakpoints.prepare_debug_run_args("FLOW-1", "test", {}, start_node_id="nonexistent")
			with self.assertRaises(frappe.ValidationError):
				breakpoints.prepare_debug_run_args("FLOW-1", "test", {}, breakpoints=["nonexistent"])

			merged, dbg = breakpoints.prepare_debug_run_args(
				"FLOW-1",
				"test",
				{"base": 1},
				breakpoints=["step_a"],
				start_node_id="step_b",
				initial_context={"user_val": 42, "_huf_steps": {"evil": 1}, "__node_outputs__": {"x": 1}},
			)
			self.assertEqual(merged, {"base": 1, "user_val": 42})
			self.assertEqual(dbg, {"breakpoints": ["step_a"], "start_node_id": "step_b"})

	def test_apply_debug_options_ignores_real_mode(self):
		payload, entry = breakpoints.apply_debug_options(
			{"a": 1}, "trig_1", _sample_graph(), "real", {"breakpoints": ["step_a"], "start_node_id": "step_b"}
		)
		self.assertEqual(payload, {"a": 1})
		self.assertEqual(entry, "trig_1")

		payload, entry = breakpoints.apply_debug_options(
			{"a": 1}, "trig_1", _sample_graph(), "test", {"breakpoints": ["step_a"], "start_node_id": "step_b"}
		)
		self.assertEqual(payload[breakpoints.DEBUG_KEY], {"breakpoints": ["step_a"]})
		self.assertEqual(entry, "step_b")


class TestVariableInspector(unittest.TestCase):
	def test_get_test_run_variables_refuses_real_run(self):
		with mock.patch.object(frappe.db, "get_value", return_value="Real"):
			with self.assertRaises(frappe.ValidationError):
				inspector.get_test_run_variables_data("RUN-REAL-1")

	def test_get_test_run_variables_redacts_and_strips_internal_keys(self):
		ctx = {
			"order_id": "ORD-123",
			"customer_name": "Alice",
			"api_token": "sk-super-secret-1234567890",
			"vars": {"flag": True, "secret_key": "my-secret"},
			"__node_outputs__": {"step_a": {"ok": True, "token": "tok_12345"}},
			"_huf_steps": {"visits": {"step_a": 1}},
			"_trigger": {"doctype": "User"},
			"gateway_event": "GE-1",
			"member": {"vars": {"private": 1}},
			breakpoints.DEBUG_KEY: {"breakpoints": ["step_b"]},
		}
		run = _fake_run(context=ctx, waiting={"type": "timer", "node_id": "step_a", "reason": "breakpoint"})
		with (
			mock.patch.object(frappe.db, "get_value", return_value="Test"),
			mock.patch.object(frappe, "get_doc", return_value=run),
		):
			res = inspector.get_test_run_variables_data("RUN-TEST-1")

		self.assertEqual(res["input"]["order_id"], "ORD-123")
		self.assertEqual(res["input"]["customer_name"], "[name]")
		self.assertNotEqual(res["input"]["api_token"], "sk-super-secret-1234567890")
		self.assertNotIn("_huf_steps", res["input"])
		self.assertNotIn("_trigger", res["input"])
		self.assertNotIn("gateway_event", res["input"])
		self.assertNotIn("member", res["input"])
		self.assertEqual(res["vars"]["flag"], True)
		self.assertEqual(res["breakpoints"], ["step_b"])
		self.assertEqual(res["node_labels"]["step_a"], "Step A")

	def test_resume_validation_rejects_sentinels_oversize_and_forbidden_keys(self):
		run = _fake_run()
		with (
			mock.patch.object(frappe.db, "get_value", return_value="Test"),
			mock.patch.object(frappe, "get_doc", return_value=run),
		):
			with self.assertRaises(frappe.ValidationError):
				inspector.resume_test_run("RUN-TEST-1", overrides={"input": {"tok": "***REDACTED***"}})
			with self.assertRaises(frappe.ValidationError):
				inspector.resume_test_run("RUN-TEST-1", overrides={"vars": {"_huf_evil": 1}})
			with self.assertRaises(frappe.ValidationError):
				inspector.resume_test_run("RUN-TEST-1", overrides={"vars": {"__node_outputs__": {}}})
			with self.assertRaises(frappe.ValidationError):
				inspector.resume_test_run("RUN-TEST-1", overrides={"steps": {"unknown_node": {}}})
			with self.assertRaises(frappe.ValidationError):
				inspector.resume_test_run("RUN-TEST-1", resume_node_id="unknown_node")
			with self.assertRaises(frappe.ValidationError):
				inspector.resume_test_run("RUN-TEST-1", overrides={"input": {"big": "x" * (65 * 1024)}})

	def test_resume_breakpoint_rewinds_ledger_and_wakes_run(self):
		k_a = step_keys.step_key("RUN-TEST-1", "step_a", 1)
		k_b = step_keys.step_key("RUN-TEST-1", "step_b", 1)
		ctx = {
			"x": 1,
			"vars": {"v": "old"},
			"__node_outputs__": {"trig_1": {"ok": 1}, "step_a": {"a": 1}, "step_b": {"b": 2}},
			"_huf_steps": {
				"visits": {"step_a": 1, "step_b": 1},
				"open": {"step_b": k_b},
				"done": {k_a: {"output": {}}, k_b: {"output": {}}},
			},
			"foreach": {"item": 1},
			"error": {"node_id": "step_b", "message": "boom"},
			"_huf_first_error": "boom",
		}
		run = _fake_run(
			status="Waiting Timer",
			current_node_id="step_b",
			context=ctx,
			waiting={"type": "timer", "node_id": "step_b", "reason": "breakpoint"},
		)
		with (
			mock.patch.object(frappe.db, "get_value", return_value="Test"),
			mock.patch.object(frappe, "get_doc", return_value=run),
			mock.patch("huf.ai.flow.engine._acquire_run_lock", return_value=True),
			mock.patch("huf.ai.flow.engine._release_run_lock"),
			mock.patch.object(frappe.db, "commit"),
			mock.patch.object(inspector.park, "wake_run", return_value=True) as wake_mock,
		):
			res = inspector.resume_test_run(
				"RUN-TEST-1",
				resume_node_id="step_a",
				overrides={"vars": {"v": "new"}, "input": {"x": 2}},
			)

		self.assertEqual(res["flow_run_id"], "RUN-TEST-1")
		wake_mock.assert_called_once_with("RUN-TEST-1", reason="breakpoint_resume", enqueue=False)
		saved_updates = run.db_set.call_args[0][0]
		self.assertEqual(saved_updates["current_node_id"], "step_a")
		self.assertEqual(saved_updates["hop_count"], 0)
		saved_ctx = json.loads(saved_updates["context_json"])
		self.assertEqual(saved_ctx["x"], 2)
		self.assertEqual(saved_ctx["vars"]["v"], "new")
		# step_a and downstream step_b outputs & step ledger cleared; trig_1 kept
		self.assertIn("trig_1", saved_ctx["__node_outputs__"])
		self.assertNotIn("step_a", saved_ctx["__node_outputs__"])
		self.assertNotIn("step_b", saved_ctx["__node_outputs__"])
		self.assertNotIn(k_a, saved_ctx["_huf_steps"]["done"])
		self.assertNotIn(k_b, saved_ctx["_huf_steps"]["done"])
		self.assertNotIn("foreach", saved_ctx)
		self.assertNotIn("error", saved_ctx)

	def test_resume_terminal_run_forks_new_test_run(self):
		ctx = {"x": 1, "vars": {"v": "old"}, "__node_outputs__": {"step_a": {"a": 1}}}
		run = _fake_run(status="Success", current_node_id="end_1", context=ctx)
		forked = _fake_run(name="RUN-TEST-FORK-2", status="Queued", current_node_id="step_a", context=ctx)

		with (
			mock.patch.object(frappe.db, "get_value", return_value="Test"),
			mock.patch.object(frappe, "get_doc", return_value=run),
			mock.patch("huf.ai.flow.app_scope.api_guards.is_app_flow", return_value=False),
			mock.patch("huf.ai.flow.engine.create_flow_run", return_value=forked) as create_mock,
			mock.patch("huf.ai.flow.engine.run_flow") as engine_run_mock,
		):
			res = inspector.resume_test_run(
				"RUN-TEST-1",
				resume_node_id="step_a",
				overrides={"vars": {"v": "forked"}},
			)

		self.assertEqual(res["flow_run_id"], "RUN-TEST-FORK-2")
		self.assertEqual(res["forked_from"], "RUN-TEST-1")
		create_mock.assert_called_once()
		self.assertEqual(create_mock.call_args.kwargs["mode"], "test")
		engine_run_mock.assert_called_once_with("RUN-TEST-FORK-2")
		# Original terminal run was never mutated
		run.db_set.assert_not_called()

	def test_api_guards_classification(self):
		from huf.ai.flow.app_scope.tests.test_api_guards import guard_of

		self.assertEqual(guard_of(debug_api.get_test_run_variables), "guard_run")
		self.assertEqual(guard_of(debug_api.resume_test_run_with_variables), "guard_run")
