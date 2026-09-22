# Copyright (c) 2026, Huf and Contributors
# For license information, please see license.txt

"""
Hub automation builder tools — typed, capability-gated tools for creating and
managing automations from the hub chat.

These handlers let privileged users (System Manager / Huf Manager) create
automations and their associated Schedule triggers from a conversation. The
draft and activate tools follow a two-phase contract: call with ``confirm=False``
to preview a diff, then again with ``confirm=True`` to apply.

Destructive operations (delete, archive) are deliberately excluded and remain
in the Automation UI, not the chat builder -- users should interact with active
automations via the desk interface rather than destroying them via chat, which
could lead to accidental data loss without visual confirmation.

All operations delegate permission checks and validation to huf.ai.automation_api,
which is the whitelisted wrapper around automation_service.
"""

import frappe
from frappe import _

from huf.ai import automation_api
from huf.ai.tools.builder import _require_builder_capability


def list_automations(status: str = None, limit: int = 20) -> dict:
	"""
	List Automations visible to the current user.

	Args:
		status: Optional status filter (Draft/Active/Paused/Error/Archived).
		limit: Max automations to return (default 20).

	Returns:
		{"automations": [...], "count": N} where each automation is a summary dict.
	"""
	_require_builder_capability()

	# Enforce limit cap
	limit = min(limit, 100)

	# Call automation_api.list_automations which enforces permissions
	results = automation_api.list_automations(status=status)

	# Truncate to limit
	truncated = results[:limit] if results else []

	return {
		"automations": truncated,
		"count": len(truncated),
	}


def draft_automation(
	automation_name: str,
	agent: str,
	instruction: str,
	schedule: str = None,
	confirm: bool = False,
) -> dict:
	"""
	Draft a new Automation, optionally with a Schedule-type trigger.

	Two-phase tool: confirm=False returns a preview of what would be created.
	confirm=True creates the automation and (if schedule is provided) also
	creates a Schedule-type Automation Trigger.

	Args:
		automation_name: Unique human-readable name (required).
		agent: Agent this automation runs as (required).
		instruction: Instruction text sent to the agent (required).
		schedule: Optional schedule interval (Hourly/Daily/Weekly/Monthly/Yearly).
			If provided and confirm=True, a Schedule trigger is created.
		confirm: False to preview, True to apply.

	Returns:
		{"automation": {...}, "confirm_required": bool, "trigger_created": bool,
		 "trigger_error": str|None, "created": bool, "diff": {...}}
	"""
	_require_builder_capability()

	confirm = _as_bool(confirm)

	# Preview phase: do not mutate
	if not confirm:
		preview = {
			"automation_name": automation_name,
			"agent": agent,
			"instruction": instruction[:100] + ("..." if len(instruction) > 100 else ""),
			"schedule": schedule,
			"will_create_trigger": bool(schedule and schedule in (
				"Hourly", "Daily", "Weekly", "Monthly", "Yearly"
			)),
		}
		return {
			"confirm_required": True,
			"created": False,
			"trigger_created": False,
			"trigger_error": None,
			"diff": preview,
		}

	# Apply phase: create automation
	try:
		automation_doc = automation_api.create_automation(
			automation_name=automation_name,
			agent=agent,
			instruction=instruction,
		)
	except Exception as e:
		frappe.log_error(title="draft_automation failed", message=str(e))
		frappe.throw(
			_("Failed to create automation: {0}").format(str(e)),
			exc=frappe.ValidationError,
		)

	# automation_api.create_automation returns doc.as_dict() already (a plain
	# dict, not a Document) -- do not call .as_dict() on it again or read
	# .name as an attribute.
	result = {
		"automation": automation_doc,
		"confirm_required": False,
		"created": True,
		"trigger_created": False,
		"trigger_error": None,
	}

	# If a valid schedule was provided, attempt to create a Schedule trigger
	if schedule and schedule in ("Hourly", "Daily", "Weekly", "Monthly", "Yearly"):
		try:
			trigger_doc = automation_api.create_trigger(
				automation=automation_doc["name"],
				trigger_type="Schedule",
				schedule_type="Interval",
				scheduled_interval=schedule,
			)
			result["trigger_created"] = True
		except Exception as e:
			# Log the error but don't fail the whole operation; automation
			# was already created successfully.
			error_msg = str(e)
			result["trigger_error"] = error_msg
			frappe.log_error(
				title="draft_automation trigger creation failed",
				message=f"Automation {automation_doc['name']} created but trigger failed: {error_msg}",
			)

	return result


def activate_automation(automation_name: str, confirm: bool = False) -> dict:
	"""
	Activate (resume) a paused or draft Automation.

	Two-phase tool: confirm=False previews the state change.
	confirm=True calls resume_automation to transition status to Active.

	Args:
		automation_name: Automation name to activate.
		confirm: False to preview, True to apply.

	Returns:
		{"automation": {...}, "confirm_required": bool, "status_changed": bool,
		 "old_status": str, "new_status": str}
	"""
	_require_builder_capability()

	confirm = _as_bool(confirm)

	# Fetch current automation
	automation_doc = automation_api.get_automation(automation_name)

	# Preview phase
	if not confirm:
		return {
			"confirm_required": True,
			"status_changed": False,
			"old_status": automation_doc.get("status"),
			"new_status": "Active",
		}

	# Apply phase: resume (status -> Active)
	try:
		result_doc = automation_api.resume_automation(automation_name)
	except Exception as e:
		frappe.log_error(title="activate_automation failed", message=str(e))
		frappe.throw(
			_("Failed to activate automation: {0}").format(str(e)),
			exc=frappe.ValidationError,
		)

	# automation_api.resume_automation also returns a plain dict already.
	return {
		"confirm_required": False,
		"status_changed": True,
		"old_status": automation_doc.get("status"),
		"new_status": result_doc.get("status"),
		"automation": result_doc,
	}


def _as_bool(value) -> bool:
	"""Coerce LLM-sent booleans — "false"/"0"/"no" strings must not be truthy."""
	if isinstance(value, str):
		return value.strip().lower() in ("true", "1", "yes")
	return bool(value)
