# Copyright (c) 2026, Tridz Technologies Pvt Ltd and contributors
# For license information, please see license.txt

"""Un-stick Automations left in ``Draft`` by an earlier run of the migration.

Earlier versions of ``migrate_agent_triggers_to_automations`` copied the
source Agent Trigger's hidden, default-less ``status`` field across, so every
migrated Automation landed in ``Draft`` (inert) even when its source was not
disabled. For each migrated Automation still in ``Draft`` whose source Agent
Trigger has ``disabled=0``, this patch sets the status to ``Active`` --
mirroring the source's disabled=0 intent, exactly like the fixed migration
now does.
"""

import frappe

from .migrate_agent_triggers_to_automations import _as_dict


PATCH_TITLE = "Repair Migrated Automation Status"


def execute():
	if not frappe.db.table_exists("Agent Trigger"):
		return

	report = {"total": 0, "repaired": 0, "failed": 0}

	names = frappe.get_all(
		"Automation",
		filters={"status": "Draft"},
		pluck="name",
	)
	report["total"] = len(names)

	for name in names:
		try:
			metadata = frappe.db.get_value("Automation", name, "metadata")
			source = _as_dict(metadata or "{}").get("migrated_from", {})
			source_name = source.get("name")
			if source.get("doctype") != "Agent Trigger" or not source_name:
				continue
			if not frappe.db.exists("Agent Trigger", source_name):
				continue
			disabled, status = frappe.db.get_value(
				"Agent Trigger", source_name, ["disabled", "status"]
			)
			if disabled or (status or "") == "Disabled":
				continue
			frappe.db.set_value("Automation", name, "status", "Active")
			report["repaired"] += 1
		except Exception:
			report["failed"] += 1
			frappe.log_error(
				title=PATCH_TITLE,
				message=f"Could not repair Automation '{name}':\n\n{frappe.get_traceback()}",
			)

	summary = (
		f"{PATCH_TITLE}: total={report['total']} repaired={report['repaired']} "
		f"failed={report['failed']}"
	)
	print(summary)
	if report["failed"]:
		frappe.log_error(title=PATCH_TITLE, message=summary)

	return report
