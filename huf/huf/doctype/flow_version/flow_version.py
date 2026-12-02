"""Immutable snapshot of a published Flow Definition."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document

SERVER_FLAG = "huf_flow_version_server"

_IMMUTABLE_FIELDS = (
	"flow_definition",
	"version_no",
	"fingerprint",
	"schema_version",
	"published_by",
	"published_at",
	"release_note",
	"source_version",
	"definition_json",
)

_ALLOWED_STATUS_TRANSITIONS = {
	("Published", "Superseded"),
	("Published", "Archived"),
	("Superseded", "Archived"),
}


def _has_server_flag(doc) -> bool:
	return bool(getattr(doc.flags, SERVER_FLAG, False) or getattr(frappe.flags, SERVER_FLAG, False))


def get_permission_query_conditions(user=None):
	"""Scope Flow Version visibility to non-system, non-app-owned Flow Definitions for non-privileged users."""
	user = user or frappe.session.user
	if user == "Administrator" or "System Manager" in frappe.get_roles(user):
		return None
	from huf.ai.flow.app_scope import access as app_access

	if app_access.is_privileged(user):
		return (
			"exists (select 1 from `tabFlow Definition` fd "
			"where fd.name = `tabFlow Version`.flow_definition and ifnull(fd.is_system, 0) = 0)"
		)
	return (
		"exists (select 1 from `tabFlow Definition` fd "
		"where fd.name = `tabFlow Version`.flow_definition "
		"and ifnull(fd.is_system, 0) = 0 and ifnull(fd.owner_app, '') = '')"
	)


def has_permission(doc, ptype=None, user=None):
	"""Enforce parent Flow Definition system/app-ownership scoping on Flow Version."""
	user = user or frappe.session.user
	if user == "Administrator" or "System Manager" in frappe.get_roles(user):
		return True
	if doc is None:
		return True
	if isinstance(doc, str):
		flow_name = frappe.db.get_value("Flow Version", doc, "flow_definition")
	elif hasattr(doc, "get"):
		flow_name = doc.get("flow_definition")
	else:
		flow_name = None
	if not flow_name:
		return False
	row = frappe.db.get_value("Flow Definition", flow_name, ["is_system", "owner_app"], as_dict=True)
	if not row:
		return False
	if row.get("is_system"):
		return False
	from huf.ai.flow.app_scope import access as app_access

	if row.get("owner_app") and not app_access.is_privileged(user):
		return False
	return True


class FlowVersion(Document):
	"""Immutable published snapshot of a Flow Definition."""

	def validate(self):
		if self.is_new():
			if not _has_server_flag(self):
				frappe.throw(
					_("Flow Versions are created automatically when a flow is published."),
					frappe.PermissionError,
				)
			return

		before = self.get_doc_before_save()
		if before is None:
			frappe.throw(_("Published Flow Versions are immutable."), frappe.PermissionError)

		for field in _IMMUTABLE_FIELDS:
			if self.get(field) != before.get(field):
				frappe.throw(_("Published Flow Versions are immutable."), frappe.PermissionError)

		if self.status != before.status:
			if not _has_server_flag(self) or (before.status, self.status) not in _ALLOWED_STATUS_TRANSITIONS:
				frappe.throw(_("Published Flow Versions are immutable."), frappe.PermissionError)

	def db_set(self, fieldname, value=None, *args, **kwargs):
		if not _has_server_flag(self):
			frappe.throw(_("Published Flow Versions are immutable."), frappe.PermissionError)
		fields = fieldname if isinstance(fieldname, dict) else {fieldname: value}
		if any(k != "status" for k in fields):
			frappe.throw(_("Published Flow Versions are immutable."), frappe.PermissionError)
		if "status" in fields and fields["status"] != self.status:
			if (self.status, fields["status"]) not in _ALLOWED_STATUS_TRANSITIONS:
				frappe.throw(_("Published Flow Versions are immutable."), frappe.PermissionError)
		return super().db_set(fieldname, value, *args, **kwargs)

	def on_trash(self):
		if not _has_server_flag(self):
			frappe.throw(_("Published Flow Versions cannot be deleted."), frappe.PermissionError)

	def before_rename(self, old_name: str, new_name: str, merge: bool = False):
		frappe.throw(_("Published Flow Versions cannot be renamed."), frappe.PermissionError)
