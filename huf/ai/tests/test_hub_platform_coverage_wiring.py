# Copyright (c) 2026, Tridz Technologies Pvt Ltd and Contributors
# See license.txt

"""
Tests for the hub platform-coverage wiring: automation/gateway tools in the
registry and BUILDER_TOOL_NAMES, and the platform-docs knowledge seed
(sources, idempotent Knowledge Input seeding, Hub Orchestrator attachment).

Run with: bench --site <site> run-tests --app huf --module huf.ai.tests.test_hub_platform_coverage_wiring
"""

from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import IntegrationTestCase


class _LazyModule:
	"""Defer heavy app imports until first use (see test_hub_triage_wiring.py)."""

	def __init__(self, module_path):
		self._module_path = module_path

	def __getattr__(self, name):
		import importlib

		return getattr(importlib.import_module(self._module_path), name)


hub_orchestrator_module = _LazyModule("huf.ai.app_seeding.hub_orchestrator")
registry_module = _LazyModule("huf.ai.tools._registry")
knowledge_seed_module = _LazyModule("huf.ai.app_seeding.hub_platform_knowledge_seed")


class TestHubPlatformCoverageWiring(IntegrationTestCase):
	def test_automation_tools_in_builder_tool_names(self):
		for name in ("list_automations", "draft_automation", "activate_automation"):
			self.assertIn(name, hub_orchestrator_module.BUILDER_TOOL_NAMES)

	def test_gateway_tools_in_builder_tool_names(self):
		for name in ("list_gateways", "draft_gateway"):
			self.assertIn(name, hub_orchestrator_module.BUILDER_TOOL_NAMES)

	def test_tools_registered_with_correct_function_path(self):
		expected = {
			"list_automations": "huf.ai.tools.hub_automation.list_automations",
			"draft_automation": "huf.ai.tools.hub_automation.draft_automation",
			"activate_automation": "huf.ai.tools.hub_automation.activate_automation",
			"list_gateways": "huf.ai.tools.hub_gateway.list_gateways",
			"draft_gateway": "huf.ai.tools.hub_gateway.draft_gateway",
		}
		found = {}
		for entry in registry_module.BUILDER_TOOLS:
			if entry["tool_name"] in expected:
				found[entry["tool_name"]] = entry["function_path"]
		for name, path in expected.items():
			self.assertEqual(found.get(name), path)

	def test_no_delete_or_credential_tool_registered(self):
		names = {entry["tool_name"] for entry in registry_module.BUILDER_TOOLS}
		self.assertNotIn("delete_automation", names)
		self.assertNotIn("archive_automation", names)
		self.assertNotIn("set_gateway_credentials", names)

	def test_instructions_mention_new_tools_and_knowledge_sources(self):
		import json
		from pathlib import Path

		seed_path = Path(frappe.get_app_path("huf")) / "huf" / "agents" / "hub-orchestrator.json"
		with open(seed_path, encoding="utf-8") as f:
			instructions = json.load(f).get("instructions", "")
		for token in ("draft_automation", "draft_gateway", "huf-automations-guide", "huf-gateways-guide"):
			self.assertIn(token, instructions)


class TestHubPlatformKnowledgeSeed(IntegrationTestCase):
	def test_sections_map_to_docs_directories(self):
		import os

		data_dir = knowledge_seed_module._data_dir()
		for section_key in knowledge_seed_module.SECTIONS:
			self.assertTrue(
				os.path.isdir(os.path.join(data_dir, section_key)),
				f"missing docs dir for section '{section_key}'",
			)

	def test_ensure_knowledge_source_skips_if_exists(self):
		with patch("frappe.db.exists", return_value=True), patch("frappe.get_doc") as get_doc:
			knowledge_seed_module._ensure_knowledge_source(
				{"source_name": "huf-automations-guide", "description": "x"}
			)
		get_doc.assert_not_called()

	def test_seed_inputs_skips_when_source_missing(self):
		with patch("frappe.db.exists", return_value=False):
			created = knowledge_seed_module._seed_knowledge_inputs_for_section(
				"automations", {"source_name": "huf-automations-guide"}
			)
		self.assertEqual(created, 0)

	def test_ensure_hub_orchestrator_knowledge_noop_when_agent_missing(self):
		with patch("frappe.db.exists", return_value=False):
			self.assertFalse(knowledge_seed_module.ensure_hub_orchestrator_knowledge())

	def test_ensure_hub_orchestrator_knowledge_attaches_mandatory_rows(self):
		agent = MagicMock()
		agent.get.return_value = []

		def exists(doctype, name=None):
			if doctype == "Agent":
				return True
			if doctype == "Knowledge Source":
				return True
			return False

		with (
			patch("frappe.db.exists", side_effect=exists),
			patch("frappe.get_doc", return_value=agent),
		):
			changed = knowledge_seed_module.ensure_hub_orchestrator_knowledge()

		self.assertTrue(changed)
		attached = [call.args[1]["knowledge_source"] for call in agent.append.call_args_list]
		self.assertIn("huf-automations-guide", attached)
		self.assertIn("huf-gateways-guide", attached)
		for call in agent.append.call_args_list:
			self.assertEqual(call.args[1]["mode"], "Mandatory")
		agent.save.assert_called_once()

	def test_ensure_hub_orchestrator_knowledge_idempotent(self):
		agent = MagicMock()
		agent.get.return_value = [
			MagicMock(knowledge_source="huf-automations-guide"),
			MagicMock(knowledge_source="huf-gateways-guide"),
		]
		with (
			patch("frappe.db.exists", return_value=True),
			patch("frappe.get_doc", return_value=agent),
		):
			changed = knowledge_seed_module.ensure_hub_orchestrator_knowledge()
		self.assertFalse(changed)
		agent.save.assert_not_called()
