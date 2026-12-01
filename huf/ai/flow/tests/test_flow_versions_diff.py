"""Unit tests for the pure flow version diff engine."""

import json
import unittest

from huf.ai.flow.versions.diff import diff_flow_graphs


class TestFlowVersionsDiff(unittest.TestCase):
	def test_identical_graphs(self):
		graph = {
			"schema_version": "1.0.0",
			"entry": "t1",
			"nodes": [
				{"id": "t1", "type": "trigger.manual", "next": "e1", "position": {"x": 0, "y": 0}},
				{"id": "e1", "type": "end", "position": {"x": 100, "y": 0}},
			],
		}
		diff = diff_flow_graphs(graph, graph)
		self.assertTrue(diff["summary"]["identical"])
		self.assertEqual(diff["nodes_added"], [])
		self.assertEqual(diff["nodes_removed"], [])
		self.assertEqual(diff["nodes_modified"], [])

	def test_layout_only_change_is_separated(self):
		before = {
			"entry": "t1",
			"nodes": [{"id": "t1", "type": "trigger.manual", "position": {"x": 0, "y": 0}}],
		}
		after = {
			"entry": "t1",
			"nodes": [{"id": "t1", "type": "trigger.manual", "position": {"x": 200, "y": 50}}],
		}
		diff = diff_flow_graphs(before, after)
		self.assertEqual(diff["summary"]["nodes_modified"], 0)
		self.assertEqual(diff["summary"]["layout_only_changes"], 1)
		self.assertFalse(diff["summary"]["identical"])

	def test_supports_dict_and_list_nodes_and_all_edge_pointers(self):
		before = {
			"entry": "t1",
			"nodes": {
				"t1": {"type": "trigger.manual", "next": "c1"},
				"c1": {"type": "condition", "config": {"on_true": "a1", "on_false": "e1"}},
				"a1": {"type": "human.approval", "config": {"approve_next": "e1", "reject_next": "e2"}},
				"e1": {"type": "end"},
				"e2": {"type": "end"},
			},
		}
		after = {
			"entry": "t1",
			"nodes": [
				{"id": "t1", "type": "trigger.manual", "next": "c1"},
				{"id": "c1", "type": "condition", "config": {"on_true": "r1", "on_false": "e1"}},
				{
					"id": "r1",
					"type": "router.llm",
					"config": {"options": [{"label": "Yes", "node_id": "a1"}], "default": "e2"},
				},
				{"id": "a1", "type": "human.approval", "config": {"approve_next": "e1", "reject_next": "e2"}},
				{"id": "e1", "type": "end"},
				{"id": "e2", "type": "end"},
			],
		}
		diff = diff_flow_graphs(before, json.dumps(after))
		self.assertEqual([n["id"] for n in diff["nodes_added"]], ["r1"])
		self.assertEqual(diff["nodes_removed"], [])
		self.assertIn({"from_id": "c1", "pointer": "config.on_true", "to_id": "r1"}, diff["edges_added"])
		self.assertIn({"from_id": "r1", "pointer": "config.options[0].node_id", "to_id": "a1"}, diff["edges_added"])
		self.assertIn({"from_id": "r1", "pointer": "config.default", "to_id": "e2"}, diff["edges_added"])
		self.assertIn({"from_id": "c1", "pointer": "config.on_true", "to_id": "a1"}, diff["edges_removed"])

	def test_parallel_and_foreach_edges_and_config_diff(self):
		before = {
			"entry": "p1",
			"nodes": [
				{"id": "p1", "type": "parallel", "config": {"branches": [["b1"], ["b2"]]}, "next": "e1"},
				{"id": "b1", "type": "agent.run", "config": {"prompt": "old"}},
				{"id": "b2", "type": "end"},
				{"id": "e1", "type": "end"},
			],
		}
		after = {
			"entry": "p1",
			"nodes": [
				{"id": "p1", "type": "parallel", "config": {"branches": [["b1"]]}, "next": "e1"},
				{"id": "b1", "type": "agent.run", "config": {"prompt": "new"}},
				{"id": "e1", "type": "end"},
			],
		}
		diff = diff_flow_graphs(before, after)
		self.assertEqual([n["id"] for n in diff["nodes_removed"]], ["b2"])
		self.assertEqual(diff["nodes_modified"][0]["id"], "b1")
		self.assertEqual(
			diff["nodes_modified"][0]["changes"],
			[{"field": "config.prompt", "before": "old", "after": "new"}],
		)
		self.assertIn({"from_id": "p1", "pointer": "config.branches[1][0]", "to_id": "b2"}, diff["edges_removed"])


if __name__ == "__main__":
	unittest.main()
