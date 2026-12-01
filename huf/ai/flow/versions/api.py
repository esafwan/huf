"""Whitelisted Flow Version APIs (every endpoint calls ``guard_flow`` first)."""

from __future__ import annotations

import frappe
from frappe import _

from huf.ai.flow.versions import service


@frappe.whitelist()
def list_flow_versions(flow_id: str, limit: int = 50, offset: int = 0) -> dict:
	"""List published versions of a flow (newest first)."""
	from huf.ai.flow.app_scope.api_guards import guard_flow

	guard_flow(flow_id, "view")
	if not frappe.has_permission("Flow Definition", "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	return service.list_versions(flow_id, limit=limit, offset=offset)


@frappe.whitelist()
def get_flow_version(flow_id: str, version: int | str) -> dict:
	"""Get a single published version snapshot (secrets redacted for non-editors)."""
	from huf.ai.flow.app_scope.api_guards import guard_flow

	guard_flow(flow_id, "view")
	if not frappe.has_permission("Flow Definition", "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	return service.get_version(flow_id, version)


@frappe.whitelist()
def compare_flow_versions(
	flow_id: str,
	from_version: int | str,
	to_version: int | str | None = None,
) -> dict:
	"""Compare two published versions, or compare ``from_version`` against current Draft."""
	from huf.ai.flow.app_scope.api_guards import guard_flow

	guard_flow(flow_id, "view")
	if not frappe.has_permission("Flow Definition", "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	return service.compare_versions(flow_id, from_version, to_version)


@frappe.whitelist(methods=["POST"])
def restore_flow_version(flow_id: str, version: int | str, release_note: str | None = None) -> dict:
	"""Restore a published version into Draft (never mutates historical versions)."""
	from huf.ai.flow.app_scope.api_guards import guard_flow

	guard_flow(flow_id, "edit")
	if not frappe.has_permission("Flow Definition", "write"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	return service.restore_version(flow_id, version, release_note=release_note)
