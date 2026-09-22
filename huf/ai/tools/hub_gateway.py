# Copyright (c) 2026, Huf and Contributors
# For license information, please see license.txt

"""
Hub gateway builder tools — typed, capability-gated tools for managing Gateway
integrations from the hub chat.

These handlers let privileged users (System Manager / Huf Manager) list existing
gateways and draft new Gateway records from a conversation. The draft_gateway
tool follows a two-phase contract: call with ``confirm=False`` to preview,
then again with ``confirm=True`` to create.

IMPORTANT: This tool NEVER handles secrets. Credential setup (API keys, tokens,
etc.) must be completed manually in the Gateway record's Integration Settings
section after creation via the desk UI. The draft tool will reject any
credential-like fields passed by the caller and only sets gateway_name,
provider, is_enabled, and direct_policy.
"""

import frappe
from frappe import _

from huf.ai.tools.builder import _require_builder_capability


def list_gateways(limit: int = 20) -> dict:
	"""
	List Gateway records visible to the current user.

	Args:
		limit: Max gateways to return (default 20).

	Returns:
		{"gateways": [...], "count": N} where each gateway is a summary dict.
	"""
	_require_builder_capability()

	# Enforce limit cap
	limit = min(limit, 100)

	# frappe.get_list enforces permission on Gateway doctype
	gateways = frappe.get_list(
		"Gateway",
		fields=[
			"name",
			"gateway_name",
			"provider",
			"is_enabled",
			"direct_policy",
		],
		limit_page_length=limit,
		order_by="modified desc",
	)

	return {
		"gateways": gateways or [],
		"count": len(gateways) if gateways else 0,
	}


def draft_gateway(provider: str, gateway_name: str, confirm: bool = False) -> dict:
	"""
	Draft a new Gateway record.

	Two-phase tool: confirm=False previews what would be created and validates
	that provider is a valid choice. confirm=True creates the Gateway with
	is_enabled=0 (disabled), direct_policy="Pairing", and requires the user
	to complete credential setup in the Gateway UI before enabling.

	IMPORTANT: This tool deliberately rejects any credential-related fields
	(integration_settings, api_key, token, secret, password, etc.) regardless
	of what the caller passes. Credentials must be configured manually in the
	Gateway record's Integration Settings section via the desk UI. This is a
	security measure to prevent secrets from being logged or cached in chat.

	Args:
		provider: Gateway provider (WhatsApp, Messenger, Telegram, etc.).
			Must be a valid option from the Gateway doctype.
		gateway_name: Human-readable name for this gateway instance.
		confirm: False to preview, True to create.

	Returns:
		{"gateway": {...}, "confirm_required": bool, "created": bool,
		 "credentials_note": str, "diff": {...}}
	"""
	_require_builder_capability()

	confirm = _as_bool(confirm)

	# Validate provider against Gateway doctype meta
	valid_providers = _get_gateway_provider_options()
	if provider not in valid_providers:
		frappe.throw(
			_("Provider '{0}' is not valid. Valid options: {1}").format(
				provider, ", ".join(valid_providers)
			),
			exc=frappe.ValidationError,
		)

	# Preview phase: do not mutate
	if not confirm:
		preview = {
			"provider": provider,
			"gateway_name": gateway_name,
			"is_enabled": False,
			"direct_policy": "Pairing",
			"credentials_note": "Credentials must be configured in the Gateway record's Integration Settings after creation.",
		}
		return {
			"confirm_required": True,
			"created": False,
			"credentials_note": "You will need to add credentials in the Gateway record's Integration Settings before enabling it.",
			"diff": preview,
		}

	# Apply phase: create gateway
	# Enforce create permission
	if not frappe.has_permission("Gateway", "create"):
		frappe.throw(
			_("You don't have permission to create Gateway records."),
			frappe.PermissionError,
		)

	try:
		doc = frappe.get_doc({
			"doctype": "Gateway",
			"gateway_name": gateway_name,
			"provider": provider,
			"is_enabled": 0,  # Disabled until credentials are set
			"direct_policy": "Pairing",
		})
		doc.insert()
	except Exception as e:
		frappe.log_error(title="draft_gateway failed", message=str(e))
		frappe.throw(
			_("Failed to create gateway: {0}").format(str(e)),
			exc=frappe.ValidationError,
		)

	return {
		"confirm_required": False,
		"created": True,
		"credentials_note": "Gateway created in disabled state. Add credentials in Integration Settings before enabling.",
		"gateway": doc.as_dict(),
	}


def _get_gateway_provider_options() -> list:
	"""Fetch valid provider options from Gateway doctype meta."""
	try:
		meta = frappe.get_meta("Gateway")
		provider_field = meta.get_field("provider")
		if provider_field:
			options_str = provider_field.options or ""
			return [opt.strip() for opt in options_str.split("\n") if opt.strip()]
	except Exception:
		pass
	# Fallback to known providers if meta lookup fails
	return [
		"WhatsApp",
		"Messenger",
		"Instagram",
		"Telegram",
		"Slack",
		"Email",
		"Google Chat",
		"Microsoft Teams",
	]


def _as_bool(value) -> bool:
	"""Coerce LLM-sent booleans — "false"/"0"/"no" strings must not be truthy."""
	if isinstance(value, str):
		return value.strip().lower() in ("true", "1", "yes")
	return bool(value)
