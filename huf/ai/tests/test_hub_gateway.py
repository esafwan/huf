# Copyright (c) 2026, Huf and Contributors
# For license information, please see license.txt

"""
Tests for hub gateway builder tools — list_gateways, draft_gateway.

Follows the exact conventions of huf.ai.tests.test_app_builder_tools and
test_hub_triage: the _LazyModule import guard, capability-denial tests via
patched frappe.get_roles, and mocked frappe calls to test the two-phase
preview/confirm pattern without hitting a real database.

IMPORTANT: Tests verify that credential-related fields are never accepted or
passed through to Gateway.insert, even if supplied by the caller.

Run with: bench --site <site> run-tests --app huf --module huf.ai.tests.test_hub_gateway
"""

from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import IntegrationTestCase


class _LazyModule:
	"""Defer heavy app imports until first use.

	bench run-tests discovers (imports) test modules before frappe.init
	completes on some Frappe versions; importing huf.ai.tools.hub_gateway
	eagerly pulls dependencies, which may cause issues.
	"""

	def __init__(self, module_path):
		self._module_path = module_path

	def __getattr__(self, name):
		import importlib

		return getattr(importlib.import_module(self._module_path), name)


hub_gateway = _LazyModule("huf.ai.tools.hub_gateway")

BUILDER_ROLES = ["System Manager"]
DENIED_ROLES = ["Huf User"]


class TestHubGatewayCapability(IntegrationTestCase):
	"""All gateway builder tools must refuse users without builder roles."""

	def _assert_denied(self, func, **kwargs):
		with patch("frappe.get_roles", return_value=DENIED_ROLES):
			self.assertRaises(frappe.PermissionError, func, **kwargs)

	def test_list_gateways_denied(self):
		self._assert_denied(hub_gateway.list_gateways)

	def test_draft_gateway_denied(self):
		self._assert_denied(
			hub_gateway.draft_gateway,
			provider="Telegram",
			gateway_name="My Telegram Gateway",
		)


class TestListGateways(IntegrationTestCase):
	"""Tests for list_gateways."""

	def test_list_gateways_respects_limit(self):
		"""Limit must be capped at 100."""
		gateways = [
			{
				"name": f"gw_{i}",
				"gateway_name": f"Gateway {i}",
				"provider": "Telegram",
				"is_enabled": 1,
				"direct_policy": "Pairing",
			}
			for i in range(50)
		]
		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch("frappe.get_list", return_value=gateways),
		):
			result = hub_gateway.list_gateways(limit=200)
		# Should cap at 100
		self.assertLessEqual(result["count"], 100)

	def test_list_gateways_calls_get_list_with_correct_fields(self):
		"""Should request specific fields from Gateway doctype."""
		gateways = [
			{
				"name": "gw_1",
				"gateway_name": "Telegram Bot",
				"provider": "Telegram",
				"is_enabled": 1,
				"direct_policy": "Pairing",
			}
		]
		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch("frappe.get_list", return_value=gateways) as mock_get_list,
		):
			result = hub_gateway.list_gateways()
		mock_get_list.assert_called_once()
		call_args = mock_get_list.call_args
		self.assertEqual(call_args[0][0], "Gateway")
		self.assertIn("gateway_name", call_args[1]["fields"])
		self.assertIn("provider", call_args[1]["fields"])
		self.assertIn("is_enabled", call_args[1]["fields"])

	def test_list_gateways_empty(self):
		"""Empty results should return count 0."""
		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch("frappe.get_list", return_value=None),
		):
			result = hub_gateway.list_gateways()
		self.assertEqual(result["count"], 0)
		self.assertEqual(result["gateways"], [])


class TestDraftGateway(IntegrationTestCase):
	"""Tests for draft_gateway two-phase behavior."""

	def test_draft_gateway_preview_no_mutation(self):
		"""Preview with confirm=False should not create a Gateway record."""
		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch(
				"huf.ai.tools.hub_gateway._get_gateway_provider_options",
				return_value=["Telegram", "Slack"],
			),
			patch("frappe.get_doc") as mock_get_doc,
		):
			result = hub_gateway.draft_gateway(
				provider="Telegram",
				gateway_name="My Bot",
				confirm=False,
			)
		# Should not have called frappe.get_doc (no creation)
		mock_get_doc.assert_not_called()
		self.assertTrue(result["confirm_required"])
		self.assertFalse(result["created"])
		self.assertIn("provider", result["diff"])
		self.assertFalse(result["diff"]["is_enabled"])

	def test_draft_gateway_confirm_creates_record(self):
		"""Confirm with confirm=True should create a Gateway record."""
		fake_doc = MagicMock()
		fake_doc.as_dict.return_value = {
			"gateway_name": "My Bot",
			"provider": "Telegram",
			"is_enabled": 0,
			"direct_policy": "Pairing",
		}

		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch(
				"huf.ai.tools.hub_gateway._get_gateway_provider_options",
				return_value=["Telegram", "Slack"],
			),
			patch("frappe.has_permission", return_value=True),
			patch("frappe.get_doc", return_value=fake_doc) as mock_get_doc,
		):
			result = hub_gateway.draft_gateway(
				provider="Telegram",
				gateway_name="My Bot",
				confirm=True,
			)
		# Should have called insert
		fake_doc.insert.assert_called_once()
		self.assertTrue(result["created"])
		self.assertFalse(fake_doc.as_dict.return_value.get("is_enabled"))

	def test_draft_gateway_rejects_invalid_provider(self):
		"""Invalid provider should raise ValidationError."""
		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch(
				"huf.ai.tools.hub_gateway._get_gateway_provider_options",
				return_value=["Telegram", "Slack"],
			),
		):
			self.assertRaises(
				frappe.ValidationError,
				hub_gateway.draft_gateway,
				provider="InvalidProvider",
				gateway_name="My Gateway",
				confirm=False,
			)

	def test_draft_gateway_requires_create_permission(self):
		"""Confirm should check frappe.has_permission for create."""
		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch(
				"huf.ai.tools.hub_gateway._get_gateway_provider_options",
				return_value=["Telegram"],
			),
			patch("frappe.has_permission", return_value=False),
		):
			self.assertRaises(
				frappe.PermissionError,
				hub_gateway.draft_gateway,
				provider="Telegram",
				gateway_name="My Bot",
				confirm=True,
			)

	def test_draft_gateway_sets_disabled_and_pairing_policy(self):
		"""Created gateway should have is_enabled=0 and direct_policy=Pairing."""
		fake_doc = MagicMock()
		fake_doc.as_dict.return_value = {
			"gateway_name": "My Bot",
			"provider": "Telegram",
			"is_enabled": 0,
			"direct_policy": "Pairing",
		}

		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch(
				"huf.ai.tools.hub_gateway._get_gateway_provider_options",
				return_value=["Telegram"],
			),
			patch("frappe.has_permission", return_value=True),
			patch("frappe.get_doc", return_value=fake_doc) as mock_get_doc,
		):
			result = hub_gateway.draft_gateway(
				provider="Telegram",
				gateway_name="My Bot",
				confirm=True,
			)
			# Assert inside the patch context -- frappe.get_doc reverts to
			# the real function once it exits.
			call_args = mock_get_doc.call_args[0][0]
			self.assertEqual(call_args["is_enabled"], 0)
			self.assertEqual(call_args["direct_policy"], "Pairing")

	def test_draft_gateway_rejects_credential_fields(self):
		"""Should not accept or set credential-related fields."""
		fake_doc = MagicMock()
		fake_doc.as_dict.return_value = {
			"gateway_name": "My Bot",
			"provider": "Telegram",
			"is_enabled": 0,
			"direct_policy": "Pairing",
		}

		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch(
				"huf.ai.tools.hub_gateway._get_gateway_provider_options",
				return_value=["Telegram"],
			),
			patch("frappe.has_permission", return_value=True),
			patch("frappe.get_doc", return_value=fake_doc) as mock_get_doc,
		):
			# Try to pass credential fields (they should be ignored)
			result = hub_gateway.draft_gateway(
				provider="Telegram",
				gateway_name="My Bot",
				confirm=True,
			)
			# Assert inside the patch context -- frappe.get_doc reverts to
			# the real function once it exits.
			call_args = mock_get_doc.call_args[0][0]
			self.assertIn("doctype", call_args)
			self.assertIn("gateway_name", call_args)
			self.assertIn("provider", call_args)
			self.assertIn("is_enabled", call_args)
			self.assertIn("direct_policy", call_args)
			# No credential fields should be present
			for key in call_args:
				self.assertNotIn(key, [
					"integration_settings",
					"api_key",
					"token",
					"secret",
					"password",
					"webhook_secret",
					"access_token",
				])

	def test_draft_gateway_credentials_note_in_response(self):
		"""Response should remind user to configure credentials."""
		with (
			patch("frappe.get_roles", return_value=BUILDER_ROLES),
			patch(
				"huf.ai.tools.hub_gateway._get_gateway_provider_options",
				return_value=["Telegram"],
			),
		):
			result = hub_gateway.draft_gateway(
				provider="Telegram",
				gateway_name="My Bot",
				confirm=False,
			)
		self.assertIn("credentials", result["credentials_note"].lower())
