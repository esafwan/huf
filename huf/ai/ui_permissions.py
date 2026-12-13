# Copyright (c) 2026, Huf and contributors
# For license information, please see license.txt

"""DocType-level write-permission checks for the SPA.

The Huf capability system covers app-level capabilities, but some pages
(Knowledge Sources, AI Providers, Memory Policies, Flows) create/edit
records through DocType CRUD whose permission lives in the DocType itself.
The SPA calls this once per page to decide whether to render create/edit
controls or a read-only banner up front, instead of failing only on Save.
"""

from __future__ import annotations

import frappe
from frappe import _

MAX_DOCTYPES_PER_CALL = 20


@frappe.whitelist()
def get_ui_permissions(doctypes) -> dict:
	"""Return {doctype: {write, create}} for the requested DocTypes.

	Only boolean permission signals are exposed - never field-level data -
	so this is safe for any authenticated user. Create gates "New" buttons,
	write gates edit controls.
	"""
	if isinstance(doctypes, str):
		doctypes = [doctypes]
	if not isinstance(doctypes, (list, tuple)):
		frappe.throw(_("doctypes must be a list of DocType names."))
	if len(doctypes) > MAX_DOCTYPES_PER_CALL:
		frappe.throw(
			_("Request at most {0} DocTypes per call.").format(MAX_DOCTYPES_PER_CALL)
		)

	result = {}
	for doctype in doctypes:
		if not isinstance(doctype, str) or not doctype.strip():
			continue
		doctype = doctype.strip()
		flags = {"write": False, "create": False}
		for ptype in flags:
			try:
				flags[ptype] = bool(
					frappe.has_permission(doctype, ptype, user=frappe.session.user, throw=False)
				)
			except Exception:
				# Unknown DocType or permission error: treat as no permission.
				flags[ptype] = False
		result[doctype] = flags
	return result
