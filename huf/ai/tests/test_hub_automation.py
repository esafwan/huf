# Copyright (c) 2026, Huf and Contributors
# For license information, please see license.txt

"""
Tests for hub automation builder tools — list_automations, draft_automation,
activate_automation.

Follows the exact conventions of huf.ai.tests.test_app_builder_tools and
test_hub_triage: the _LazyModule import guard, capability-denial tests via
patched frappe.get_roles, and mocked automation_api calls to test the
two-phase preview/confirm pattern without hitting a real database.

Run with: bench --site <site> run-tests --app huf --module huf.ai.tests.test_hub_automation
"""

from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import IntegrationTestCase


class _LazyModule:
	"""Defer heavy app imports until first use.

	bench run-tests discovers (imports) test modules before frappe.init
	completes on some Frappe versions; importing huf.ai.tools.hub_automation
	eagerly pulls dependencies, which may cause issues.
	"""

	def __init__(self, module_path):
		self._module_path = module_path

	def __getattr__(self, name):
		import importlib

		return getattr(importlib.import_module(self._module_path), name)


hub_automation = _LazyModule("huf.ai.tools.hub_automation")

BUILDER_ROLES = ["System Manager"]
DENIED_ROLES = ["Huf User"]


class TestHubAutomationCapability(IntegrationTestCase):
	"""All automation builder tools must refuse users without builder roles."""

	def _assert_denied(self, func, **kwargs):
		with patch("frappe.get_roles", return_value=DENIED_ROLES):
			self.assertRaises(frappe.PermissionError, func, **kwargs)

	def test_list_automations_denied(self):
		self._assert_denied(hub_automation.list_automations)

	def test_draft_automation_denied(self):
		self._assert_denied(
			hub_automation.draft_automation,
			automation_name="Test",
			agent="Agent",
			instruction="Do something",
		)

	def test_activate_automation_denied(self):
		self._assert_denied(
			hub_automation.activate_automation,
			automation_name="Test",
		)


class TestListAutomations(IntegrationTestCase):
	"""Tests for list_automations."""

	def test_list_automations_respects_limit(self):
		"""Limit must be capped at 100."""
		automations = [
			{"name": f"auto_{i}", "automation_name": f"Automation {i}", "status": "Draft"}
			for i in range(50)
		]
		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch("huf.ai.automation_api.list_automations", return_value=automations),
		):
			result = hub_automation.list_automations(limit=200)
		# Should cap at 100
		self.assertLessEqual(result["count"], 100)

	def test_list_automations_with_status_filter(self):
		"""Should pass status filter through to automation_api."""
		automations = [{"name": "auto_1", "automation_name": "Active Auto", "status": "Active"}]
		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch(
				"huf.ai.automation_api.list_automations",
				return_value=automations,
			) as mock_api,
		):
			result = hub_automation.list_automations(status="Active")
		mock_api.assert_called_once_with(status="Active")
		self.assertEqual(result["count"], 1)

	def test_list_automations_empty(self):
		"""Empty results should return count 0."""
		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch("huf.ai.automation_api.list_automations", return_value=[]),
		):
			result = hub_automation.list_automations()
		self.assertEqual(result["count"], 0)
		self.assertEqual(result["automations"], [])


class TestDraftAutomation(IntegrationTestCase):
	"""Tests for draft_automation two-phase behavior."""

	def test_draft_automation_preview_no_mutation(self):
		"""Preview with confirm=False should not call automation_api.create_automation."""
		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch("huf.ai.automation_api.create_automation") as mock_create,
		):
			result = hub_automation.draft_automation(
				automation_name="Test Auto",
				agent="Test Agent",
				instruction="Do something",
				confirm=False,
			)
		# Should not have called create_automation
		mock_create.assert_not_called()
		self.assertTrue(result["confirm_required"])
		self.assertFalse(result["created"])
		self.assertIn("automation_name", result["diff"])

	def test_draft_automation_confirm_creates_automation(self):
		"""Confirm with confirm=True should call create_automation."""
		fake_doc = MagicMock()
		fake_doc.name = "test-auto"
		fake_doc.as_dict.return_value = {"name": "test-auto", "status": "Draft"}

		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch(
				"huf.ai.automation_api.create_automation",
				return_value=fake_doc,
			) as mock_create,
		):
			result = hub_automation.draft_automation(
				automation_name="Test Auto",
				agent="Test Agent",
				instruction="Do something",
				confirm=True,
			)
		mock_create.assert_called_once_with(
			automation_name="Test Auto",
			agent="Test Agent",
			instruction="Do something",
		)
		self.assertTrue(result["created"])
		self.assertFalse(result["trigger_created"])

	def test_draft_automation_with_valid_schedule_creates_trigger(self):
		"""Confirm with schedule should create both automation and trigger."""
		fake_auto_doc = MagicMock()
		fake_auto_doc.name = "test-auto"
		fake_auto_doc.as_dict.return_value = {"name": "test-auto", "status": "Draft"}

		fake_trigger_doc = MagicMock()
		fake_trigger_doc.as_dict.return_value = {"trigger_type": "Schedule"}

		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch(
				"huf.ai.automation_api.create_automation",
				return_value=fake_auto_doc,
			),
			patch(
				"huf.ai.automation_api.create_trigger",
				return_value=fake_trigger_doc,
			) as mock_trigger,
		):
			result = hub_automation.draft_automation(
				automation_name="Test Auto",
				agent="Test Agent",
				instruction="Do something",
				schedule="Daily",
				confirm=True,
			)
		mock_trigger.assert_called_once()
		call_kwargs = mock_trigger.call_args[1]
		self.assertEqual(call_kwargs["automation"], "test-auto")
		self.assertEqual(call_kwargs["trigger_type"], "Schedule")
		self.assertEqual(call_kwargs["schedule_type"], "Interval")
		self.assertEqual(call_kwargs["scheduled_interval"], "Daily")
		self.assertTrue(result["trigger_created"])

	def test_draft_automation_invalid_schedule_preview(self):
		"""Preview with invalid schedule should indicate no trigger would be created."""
		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
		):
			result = hub_automation.draft_automation(
				automation_name="Test Auto",
				agent="Test Agent",
				instruction="Do something",
				schedule="InvalidSchedule",
				confirm=False,
			)
		self.assertFalse(result["diff"]["will_create_trigger"])

	def test_draft_automation_trigger_creation_failure_swallowed(self):
		"""Trigger creation failure should log error but not fail automation creation."""
		fake_auto_doc = MagicMock()
		fake_auto_doc.name = "test-auto"
		fake_auto_doc.as_dict.return_value = {"name": "test-auto", "status": "Draft"}

		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch(
				"huf.ai.automation_api.create_automation",
				return_value=fake_auto_doc,
			),
			patch(
				"huf.ai.automation_api.create_trigger",
				side_effect=Exception("Trigger creation failed"),
			),
			patch("frappe.log_error") as mock_log,
		):
			result = hub_automation.draft_automation(
				automation_name="Test Auto",
				agent="Test Agent",
				instruction="Do something",
				schedule="Daily",
				confirm=True,
			)
		# Automation should be created
		self.assertTrue(result["created"])
		# Trigger failure should be reported, not fail the whole operation
		self.assertFalse(result["trigger_created"])
		self.assertIsNotNone(result["trigger_error"])
		mock_log.assert_called()


class TestActivateAutomation(IntegrationTestCase):
	"""Tests for activate_automation two-phase behavior."""

	def test_activate_automation_preview_no_mutation(self):
		"""Preview with confirm=False should not call resume_automation."""
		fake_doc = {"status": "Draft", "name": "test-auto"}

		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch(
				"huf.ai.automation_api.get_automation",
				return_value=fake_doc,
			),
			patch("huf.ai.automation_api.resume_automation") as mock_resume,
		):
			result = hub_automation.activate_automation(
				automation_name="test-auto",
				confirm=False,
			)
		mock_resume.assert_not_called()
		self.assertTrue(result["confirm_required"])
		self.assertFalse(result["status_changed"])
		self.assertEqual(result["old_status"], "Draft")
		self.assertEqual(result["new_status"], "Active")

	def test_activate_automation_confirm_resumes(self):
		"""Confirm with confirm=True should call resume_automation."""
		get_auto_doc = {"status": "Draft", "name": "test-auto"}
		resume_auto_doc = MagicMock()
		resume_auto_doc.get.return_value = "Active"
		resume_auto_doc.as_dict.return_value = {"status": "Active", "name": "test-auto"}

		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch(
				"huf.ai.automation_api.get_automation",
				return_value=get_auto_doc,
			),
			patch(
				"huf.ai.automation_api.resume_automation",
				return_value=resume_auto_doc,
			) as mock_resume,
		):
			result = hub_automation.activate_automation(
				automation_name="test-auto",
				confirm=True,
			)
		mock_resume.assert_called_once_with("test-auto")
		self.assertTrue(result["status_changed"])
		self.assertEqual(result["new_status"], "Active")
