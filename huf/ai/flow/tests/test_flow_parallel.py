"""Concurrency, timeout, join-policy, isolation, and validation tests for Flow parallel & parallel foreach."""

from __future__ import annotations

import threading
import time
import unittest
from unittest.mock import patch

from huf.ai.flow import engine as flow_engine
from huf.ai.flow.parallel.context import FlowWorkerContext, WorkerFlowRunProxy, merge_worker_contexts
from huf.ai.flow.parallel.executor import exec_foreach_parallel, exec_parallel
from huf.ai.flow.testrun import gate as test_gate
from huf.ai.graph.executor import GraphContext
from huf.ai.graph.validation.flow_validation import validate_flow
from huf.ai.graph.validation.parallel_checks import flow_parallel_body_issues
from huf.ai.graph.validator import MODE_PUBLISH, validate_flow_graph


class _FakeFlowRun:
	name = "_fake-parallel-run"
	run_mode = "Test"
	status = "Running"
	conversation = "CONV-PARENT-LOCK"
	waiting = None
	context_json = None
	trigger_payload = None

	def db_set(self, *args, **kwargs):
		raise AssertionError("Worker must never call db_set on parent FlowRun")


def _context_factory(parent_flow_run, parent_settings, worker_ctx):
	import copy

	w_run = WorkerFlowRunProxy(parent_flow_run)
	w_settings = copy.copy(parent_settings)
	w_settings["_parallel_worker"] = True
	w_settings["context"] = worker_ctx
	if hasattr(w_settings, "context"):
		w_settings.context = worker_ctx
	if hasattr(w_settings, "conversation"):
		w_settings.conversation = None
	return w_run, w_settings


def _settings_for(nodes: list[dict], *, data: dict | None = None, limits: dict | None = None) -> dict:
	default_limits = {
		"max_nodes": 100,
		"max_rows": 1000,
		"max_output_bytes": 1_000_000,
		"max_parallel_calls": 8,
		"max_foreach_iterations": 100,
		"max_external_calls": 100,
		"max_writes": 50,
		"max_wall_time_ms": 60_000,
		"fail_closed": True,
	}
	if limits:
		default_limits.update(limits)
	defn = {
		"ir_version": "1.0",
		"nodes": nodes,
		"entry": nodes[0]["id"],
		"contract": {
			"input_schema": {"type": "object"},
			"output_schema": {"type": "object"},
			"applies_when": [],
			"permission_envelope": {"read": [], "write": [], "http": "none", "code": "none"},
			"limits": default_limits,
		},
	}
	ctx = GraphContext(dict(data or {}), run_id="_fake-parallel-run")
	return flow_engine.FlowRunContext(defn, flow_run=_FakeFlowRun(), version=flow_engine.PinnedVersion.pin(defn), context=ctx)


def _transform_node(nid: str, value) -> dict:
	return {
		"id": nid,
		"type": "transform",
		"config": {"op": "coalesce", "input": {"values": [value]}},
	}


class TestFlowParallelExecution(unittest.TestCase):
	def test_parallel_join_all_deterministic_order_and_merges_outputs(self):
		p_node = {"id": "p", "type": "parallel", "config": {"branches": [["b0"], ["b1"]], "join": "all"}}
		b0 = _transform_node("b0", "first")
		b1 = _transform_node("b1", "second")
		settings = _settings_for([p_node, b0, b1])

		def fake_exec(fr, node, st):
			if node["id"] == "b0":
				time.sleep(0.05)  # slower than b1
			return {"status": "success", "output": node["config"]["input"]["values"][0]}

		with patch.object(flow_engine, "_execute_node", side_effect=fake_exec), patch.object(flow_engine, "_persist_context"):
			res = exec_parallel(_FakeFlowRun(), p_node, p_node["config"], settings, context_factory=_context_factory)

		self.assertEqual(res["status"], "success")
		self.assertEqual(res["output"]["results"], ["first", "second"])
		self.assertEqual(res["output"]["branches_completed"], 2)
		ctx = settings.context
		self.assertEqual(ctx.node_outputs["b0"], "first")
		self.assertEqual(ctx.node_outputs["b1"], "second")

	def test_parallel_join_any_returns_fastest_winner(self):
		p_node = {"id": "p", "type": "parallel", "config": {"branches": [["slow"], ["fast"]], "join": "any"}}
		slow = _transform_node("slow", "slow_val")
		fast = _transform_node("fast", "fast_val")
		settings = _settings_for([p_node, slow, fast])

		def fake_exec(fr, node, st):
			if node["id"] == "slow":
				time.sleep(0.2)
				return {"status": "success", "output": "slow_val"}
			return {"status": "success", "output": "fast_val"}

		with patch.object(flow_engine, "_execute_node", side_effect=fake_exec), patch.object(flow_engine, "_persist_context"):
			res = exec_parallel(_FakeFlowRun(), p_node, p_node["config"], settings, context_factory=_context_factory)

		self.assertEqual(res["status"], "success")
		self.assertEqual(res["output"]["winner_index"], 1)
		self.assertEqual(res["output"]["winner_output"], "fast_val")

	def test_parallel_all_settled_collects_failures(self):
		p_node = {"id": "p", "type": "parallel", "config": {"branches": [["ok_b"], ["bad_b"]], "join": "all_settled"}}
		ok_b = _transform_node("ok_b", "good")
		bad_b = _transform_node("bad_b", "bad")
		settings = _settings_for([p_node, ok_b, bad_b])

		def fake_exec(fr, node, st):
			if node["id"] == "bad_b":
				return {"status": "failed", "error": "boom"}
			return {"status": "success", "output": "good"}

		with patch.object(flow_engine, "_execute_node", side_effect=fake_exec), patch.object(flow_engine, "_persist_context"):
			res = exec_parallel(_FakeFlowRun(), p_node, p_node["config"], settings, context_factory=_context_factory)

		self.assertEqual(res["status"], "success")
		self.assertEqual(res["output"]["branches_completed"], 1)
		self.assertTrue(res["output"]["branches"][0]["ok"])
		self.assertFalse(res["output"]["branches"][1]["ok"])
		self.assertEqual(res["output"]["branches"][1]["error"], "boom")

	def test_parallel_branch_timeout(self):
		p_node = {
			"id": "p",
			"type": "parallel",
			"config": {"branches": [["b0"], ["b1"]], "join": "all", "branch_timeout_s": 0.05},
		}
		b0 = _transform_node("b0", "a")
		b1 = _transform_node("b1", "b")
		settings = _settings_for([p_node, b0, b1])

		def fake_exec(fr, node, st):
			if node["id"] == "b1":
				time.sleep(0.3)
			return {"status": "success", "output": "ok"}

		with patch.object(flow_engine, "_execute_node", side_effect=fake_exec), patch.object(flow_engine, "_persist_context"):
			res = exec_parallel(_FakeFlowRun(), p_node, p_node["config"], settings, context_factory=_context_factory)

		self.assertEqual(res["status"], "failed")
		self.assertIn("timed out", res["error"])

	def test_parallel_disallowed_nodes_and_waiting_rejected_at_runtime(self):
		for bad_type, extra_cfg in (
			("wait", {"duration": 1}),
			("human.approval", {"message": "hi", "approver_type": "role", "approver_role": "System Manager"}),
			("code.run", {"code": "1+1"}),
			("handoff", {"message": "bye"}),
			("flow.call", {"flow_id": "F-1", "mode": "wait"}),
		):
			p_node = {"id": "p", "type": "parallel", "config": {"branches": [["bad"]], "join": "all"}}
			bad = {"id": "bad", "type": bad_type, "config": extra_cfg}
			settings = _settings_for([p_node, bad])
			res = exec_parallel(_FakeFlowRun(), p_node, p_node["config"], settings, context_factory=_context_factory)
			self.assertEqual(res["status"], "failed")
			self.assertIn("cannot run inside a parallel branch", res["error"])

	def test_parallel_worker_isolates_conversation_and_blocks_db_set(self):
		p_node = {"id": "p", "type": "parallel", "config": {"branches": [["b0"]], "join": "all"}}
		b0 = _transform_node("b0", "ok")
		settings = _settings_for([p_node, b0])
		seen_conv = []

		def fake_exec(fr, node, st):
			seen_conv.append(fr.conversation)
			fr.db_set("last_agent_run", "AR-1")  # must not raise on _FakeFlowRun
			return {"status": "success", "output": "ok"}

		with patch.object(flow_engine, "_execute_node", side_effect=fake_exec), patch.object(flow_engine, "_persist_context"):
			res = exec_parallel(_FakeFlowRun(), p_node, p_node["config"], settings, context_factory=_context_factory)

		self.assertEqual(res["status"], "success")
		self.assertEqual(seen_conv, [None])

	def test_merge_worker_contexts_conflict_and_additive_writes(self):
		ctx = GraphContext({"_doc_create_count": 2}, run_id="r1")
		err = merge_worker_contexts(
			ctx,
			[{"data_diff": {"x": 1}, "writes_delta": 2}, {"data_diff": {"x": 2}, "writes_delta": 1}],
			node_id="p",
		)
		self.assertIn("conflicting values", err)

		err2 = merge_worker_contexts(
			ctx,
			[{"data_diff": {"x": 1}, "writes_delta": 3}, {"data_diff": {"y": 2}, "writes_delta": 3}],
			node_id="p",
			max_writes=5,
		)
		self.assertIn("exceeded max_writes", err2)

	def test_foreach_parallel_bounded_concurrency_and_skip(self):
		fe_node = {
			"id": "fe",
			"type": "foreach",
			"config": {
				"items": {"$from": "input.items"},
				"body": ["step"],
				"max_iterations": 20,
				"on_item_error": "skip",
				"collect": {"$from": "step"},
				"mode": "parallel",
				"max_parallel_calls": 2,
			},
		}
		step = _transform_node("step", {"$from": "foreach.item"})
		settings = _settings_for([fe_node, step], data={"items": [1, 2, 3, 4, 5, 6]})

		lock = threading.Lock()
		active = 0
		max_seen = 0

		def fake_exec(fr, node, st):
			nonlocal active, max_seen
			with lock:
				active += 1
				max_seen = max(max_seen, active)
			try:
				time.sleep(0.02)
				val = st["context"].resolve({"$from": "foreach.item"})
				if val == 3:
					return {"status": "failed", "error": "skip me"}
				return {"status": "success", "output": val * 10}
			finally:
				with lock:
					active -= 1

		with patch.object(flow_engine, "_execute_node", side_effect=fake_exec), patch.object(flow_engine, "_persist_context"):
			res = exec_foreach_parallel(
				_FakeFlowRun(), fe_node, fe_node["config"], settings, [1, 2, 3, 4, 5, 6], context_factory=_context_factory
			)

		self.assertEqual(res["status"], "success")
		self.assertLessEqual(max_seen, 2)
		self.assertEqual(res["output"], [10, 20, 40, 50, 60])
		self.assertEqual(len(res["skipped"]), 1)
		self.assertEqual(res["skipped"][0]["index"], 2)

	def test_parallel_join_all_failure_does_not_merge_partial_branch_context(self):
		p_node = {"id": "p", "type": "parallel", "config": {"branches": [["b0"], ["b1"]], "join": "all", "on_branch_error": "fail"}}
		b0 = _transform_node("b0", "ok")
		b1 = _transform_node("b1", "bad")
		settings = _settings_for([p_node, b0, b1])

		def fake_exec(fr, node, st):
			if node["id"] == "b1":
				return {"status": "failed", "error": "boom"}
			st.context.set("leaked", "should_not_merge")
			return {"status": "success", "output": "ok"}

		with patch.object(flow_engine, "_execute_node", side_effect=fake_exec), patch.object(flow_engine, "_persist_context"):
			res = exec_parallel(_FakeFlowRun(), p_node, p_node["config"], settings, context_factory=_context_factory)

		self.assertEqual(res["status"], "failed")
		self.assertNotIn("b0", settings.context.node_outputs)
		self.assertNotIn("leaked", settings.context.data)

	def test_worker_context_rebinds_flow_run_step_ids_and_step_test_scope(self):
		p_node = {"id": "p", "type": "parallel", "config": {"branches": [["b0"]], "join": "all"}}
		b0 = _transform_node("b0", "ok")
		settings = _settings_for([p_node, b0])
		settings.context.step_ids = frozenset({"p", "b0"})

		with test_gate.step_test_scope():
			wc = FlowWorkerContext(_FakeFlowRun(), settings)
			self.assertTrue(wc.step_test_active)
			seen = {}

			def check_worker(w_run, w_settings, w_ctx):
				seen["is_proxy"] = isinstance(w_run, WorkerFlowRunProxy)
				seen["settings_flow_run_is_proxy"] = w_settings.flow_run is w_run
				seen["step_ids"] = w_ctx.step_ids
				seen["step_test_active"] = test_gate.step_test_active()
				return "ok"

			with patch("huf.ai.flow.parallel.context.frappe.init"), patch("huf.ai.flow.parallel.context.frappe.connect"), patch(
				"huf.ai.flow.parallel.context.frappe.destroy"
			), patch("huf.ai.flow.parallel.context.frappe.set_user"), patch("huf.ai.flow.parallel.context.frappe.db"):
				# Run in a fresh thread without site bound on frappe.local
				out = [None]
				t = threading.Thread(target=lambda: out.__setitem__(0, wc.run(check_worker, settings.context)))
				t.start()
				t.join()

			self.assertEqual(out[0], "ok")
			self.assertTrue(seen["is_proxy"])
			self.assertTrue(seen["settings_flow_run_is_proxy"])
			self.assertEqual(seen["step_ids"], frozenset({"p", "b0"}))
			self.assertTrue(seen["step_test_active"])


class TestParallelValidationRules(unittest.TestCase):
	def _base_graph(self, *, join="all", downstream_ref=False, cross_ref=False):
		nodes = [
			{"id": "trig", "type": "trigger.webhook", "config": {"method": "POST", "secret": "secret-token-12345678901234567890"}, "next": "par"},
			{"id": "par", "type": "parallel", "config": {"branches": [["b1"], ["b2"]], "join": join}, "next": "end"},
			{"id": "b1", "type": "transform", "config": {"op": "coalesce", "input": {"values": ["a"]}}},
			{
				"id": "b2",
				"type": "transform",
				"config": {"op": "coalesce", "input": {"values": [{"$from": "b1"} if cross_ref else "b"]}},
			},
			{
				"id": "end",
				"type": "output",
				"config": {"value": {"$from": "b1"} if downstream_ref else {"$from": "par"}},
			},
		]
		return {
			"schema_version": "1.0.0",
			"profile": "flow",
			"fingerprint": "0" * 64,
			"nodes": nodes,
			"entry": "trig",
			"contract": {
				"input_schema": {"type": "object"},
				"output_schema": {"type": "object"},
				"applies_when": [],
				"permission_envelope": {"read": [], "write": [], "http": "none", "code": "none"},
				"limits": {
					"max_nodes": 50,
					"max_rows": 100,
					"max_output_bytes": 100_000,
					"max_parallel_calls": 8,
					"max_foreach_iterations": 100,
					"max_external_calls": 100,
					"max_writes": 10,
					"max_wall_time_ms": 60_000,
					"fail_closed": True,
				},
			},
		}

	def test_join_any_forbids_downstream_branch_ref(self):
		res = validate_flow_graph(self._base_graph(join="any", downstream_ref=True))
		self.assertFalse(res.ok)
		self.assertTrue(any(e.code == "PARALLEL_ANY_BRANCH_REFERENCE" for e in res.errors))

	def test_cross_branch_ref_forbidden(self):
		res = validate_flow_graph(self._base_graph(join="all", cross_ref=True))
		self.assertFalse(res.ok)
		self.assertTrue(any(e.code == "FORWARD_REFERENCE" for e in res.errors))

	def test_flow_validation_rejects_wait_in_parallel_branch(self):
		g = self._base_graph(join="all")
		g["nodes"][2] = {"id": "b1", "type": "wait", "config": {"mode": "duration", "duration": {"value": 5, "unit": "minutes"}}}
		fv = validate_flow(g, MODE_PUBLISH)
		self.assertFalse(fv.ok)
		self.assertTrue(any(i.code == "WAIT_IN_PARALLEL" for i in fv.issues))

	def test_flow_parallel_body_issues_ignores_sequential_foreach(self):
		nodes_seq = [
			{"id": "fe", "type": "foreach", "config": {"mode": "sequential", "body": ["c1"]}},
			{"id": "c1", "type": "code.run", "config": {"code": "1+1"}},
		]
		self.assertEqual(flow_parallel_body_issues(nodes_seq), [])

		nodes_par = [
			{"id": "fe", "type": "foreach", "config": {"mode": "parallel", "body": ["c1"]}},
			{"id": "c1", "type": "code.run", "config": {"code": "1+1"}},
		]
		issues = flow_parallel_body_issues(nodes_par)
		self.assertTrue(any(i.code == "DISALLOWED_IN_PARALLEL" for i in issues))


if __name__ == "__main__":
	unittest.main()
