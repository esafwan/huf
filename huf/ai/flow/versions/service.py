"""Backend service for Flow Version snapshots, redaction, diffing, and safe restore."""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.utils import now_datetime

from huf.ai.flow.app_scope.access import is_privileged
from huf.ai.flow.app_scope.api_guards import is_app_flow
from huf.ai.flow.app_scope.drafts import save_app_draft
from huf.ai.flow.support.redact import can_see_secrets, definition_for_user, drop_webhook_secrets, hide_webhook_secrets
from huf.ai.flow.support.trigger_sample import drop_samples
from huf.ai.flow.versions.diff import diff_flow_graphs
from huf.ai.graph.executor import PinnedVersion
from huf.huf.doctype.flow_version.flow_version import SERVER_FLAG


def _parse_json(raw: str | dict | None) -> dict:
	if isinstance(raw, dict):
		return raw
	if isinstance(raw, str) and raw.strip():
		try:
			parsed = json.loads(raw)
			return parsed if isinstance(parsed, dict) else {}
		except (json.JSONDecodeError, TypeError):
			return {}
	return {}


def _sanitized_snapshot(raw: str | dict | None) -> tuple[dict, str, str]:
	"""Return ``(clean_graph, canonical_json_str, fingerprint)`` with secrets & samples stripped."""
	graph = _parse_json(raw)
	clean = drop_webhook_secrets(drop_samples(graph))
	pinned = PinnedVersion.pin(clean)
	return pinned.graph, json.dumps(pinned.graph, sort_keys=True), pinned.fingerprint


def _next_version_no(flow_name: str) -> int:
	rows = frappe.db.sql(
		"SELECT COALESCE(MAX(version_no), 0) FROM `tabFlow Version` WHERE flow_definition = %s FOR UPDATE",
		(flow_name,),
	)
	return int((rows[0][0] if rows else 0) or 0) + 1


def create_published_version(
	flow_doc,
	release_note: str | None = None,
	published_by: str | None = None,
	source_version: int | None = None,
):
	"""Create an immutable Published ``Flow Version`` snapshot if content changed since latest Published."""
	if getattr(flow_doc, "status", None) != "Active":
		return None

	clean_graph, clean_json, fp = _sanitized_snapshot(flow_doc.definition_json)

	latest = frappe.get_all(
		"Flow Version",
		filters={"flow_definition": flow_doc.name, "status": "Published"},
		fields=["name", "version_no", "fingerprint"],
		order_by="version_no desc",
		limit_page_length=1,
	)
	if latest and latest[0].get("fingerprint") == fp:
		return None

	next_no = _next_version_no(flow_doc.name)
	note = release_note if release_note is not None else getattr(flow_doc.flags, "release_note", None)
	author = published_by or getattr(flow_doc.flags, "published_by", None) or frappe.session.user
	src_ver = source_version if source_version is not None else getattr(flow_doc.flags, "source_version", None)

	prev_flag = getattr(frappe.flags, SERVER_FLAG, False)
	frappe.flags[SERVER_FLAG] = True
	try:
		for row in latest:
			prev_doc = frappe.get_doc("Flow Version", row["name"])
			prev_doc.flags[SERVER_FLAG] = True
			prev_doc.status = "Superseded"
			prev_doc.save(ignore_permissions=True)

		ver_doc = frappe.get_doc(
			{
				"doctype": "Flow Version",
				"flow_definition": flow_doc.name,
				"version_no": next_no,
				"status": "Published",
				"fingerprint": fp,
				"schema_version": clean_graph.get("schema_version") or flow_doc.schema_version,
				"published_by": author,
				"published_at": now_datetime(),
				"release_note": (note or "").strip() or None,
				"source_version": src_ver,
				"definition_json": clean_json,
			}
		)
		ver_doc.flags[SERVER_FLAG] = True
		ver_doc.insert(ignore_permissions=True)
		return ver_doc
	finally:
		frappe.flags[SERVER_FLAG] = prev_flag


def snapshot_on_republish(flow_doc) -> None:
	"""Called from ``FlowDefinition.on_update`` inside the same transaction."""
	if getattr(flow_doc, "status", None) != "Active":
		return
	if not getattr(flow_doc.flags, "_huf_republish", False):
		return
	create_published_version(flow_doc)


def cascade_delete_versions(flow_name: str) -> None:
	"""Called from ``FlowDefinition.on_trash`` to remove child Flow Versions."""
	names = frappe.get_all("Flow Version", filters={"flow_definition": flow_name}, pluck="name")
	if not names:
		return
	prev_flag = getattr(frappe.flags, SERVER_FLAG, False)
	frappe.flags[SERVER_FLAG] = True
	try:
		for name in names:
			frappe.delete_doc("Flow Version", name, ignore_permissions=True, force=True)
	finally:
		frappe.flags[SERVER_FLAG] = prev_flag


def _get_flow_doc(flow_id: str, perm: str = "read"):
	if not frappe.db.exists("Flow Definition", flow_id):
		frappe.throw(_("Flow {0} was not found").format(flow_id), frappe.DoesNotExistError)
	doc = frappe.get_doc("Flow Definition", flow_id)
	if not frappe.has_permission("Flow Definition", perm, doc=doc):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	return doc


def _get_version_doc(flow_id: str, version: int | str):
	if isinstance(version, int) or (isinstance(version, str) and version.isdigit()):
		name = frappe.db.get_value(
			"Flow Version",
			{"flow_definition": flow_id, "version_no": int(version)},
			"name",
		)
	else:
		name = frappe.db.get_value(
			"Flow Version",
			{"flow_definition": flow_id, "name": str(version)},
			"name",
		)
	if not name:
		frappe.throw(_("Flow Version {0} was not found").format(version), frappe.DoesNotExistError)
	return frappe.get_doc("Flow Version", name)


def _redact_graph_for_doc(flow_doc, raw_json: str | dict | None) -> dict:
	graph = _parse_json(raw_json)
	return drop_samples(graph) if can_see_secrets(flow_doc) else hide_webhook_secrets(graph)


def _preserve_live_webhook_secrets(restored_graph: dict, current_graph: dict) -> dict:
	"""Keep live ``trigger.webhook`` secrets from ``current_graph``; never resurrect retired ones."""
	current_nodes = current_graph.get("nodes") or []
	if isinstance(current_nodes, dict):
		current_nodes = list(current_nodes.values())
	secrets_by_id: dict[str, str] = {}
	fallback_secret: str | None = None
	for node in current_nodes:
		if not isinstance(node, dict) or node.get("type") != "trigger.webhook":
			continue
		cfg = node.get("config") or {}
		secret = cfg.get("secret") if isinstance(cfg, dict) else None
		if secret:
			if node.get("id"):
				secrets_by_id[str(node["id"])] = secret
			if fallback_secret is None:
				fallback_secret = secret

	restored_nodes = restored_graph.get("nodes") or []
	iter_nodes = restored_nodes.values() if isinstance(restored_nodes, dict) else restored_nodes
	for node in iter_nodes:
		if not isinstance(node, dict) or node.get("type") != "trigger.webhook":
			continue
		cfg = node.setdefault("config", {})
		if not isinstance(cfg, dict):
			continue
		cfg.pop("secret_hidden", None)
		live = secrets_by_id.get(str(node.get("id") or "")) or fallback_secret
		if live:
			cfg["secret"] = live
		else:
			cfg.pop("secret", None)
	return restored_graph


def list_versions(flow_id: str, limit: int = 50, offset: int = 0) -> dict:
	flow_doc = _get_flow_doc(flow_id, "read")
	lim = max(1, min(int(limit or 50), 200))
	off = max(0, int(offset or 0))
	rows = frappe.get_all(
		"Flow Version",
		filters={"flow_definition": flow_doc.name},
		fields=[
			"name",
			"version_no",
			"status",
			"fingerprint",
			"schema_version",
			"published_by",
			"published_at",
			"release_note",
			"source_version",
		],
		order_by="version_no desc",
		limit_start=off,
		limit_page_length=lim,
	)
	total = frappe.db.count("Flow Version", {"flow_definition": flow_doc.name})
	return {
		"flow_id": flow_doc.flow_id,
		"current_status": flow_doc.status,
		"total": total,
		"versions": rows,
	}


def get_version(flow_id: str, version: int | str) -> dict:
	flow_doc = _get_flow_doc(flow_id, "read")
	ver = _get_version_doc(flow_doc.name, version)
	return {
		"name": ver.name,
		"flow_id": flow_doc.flow_id,
		"version_no": ver.version_no,
		"status": ver.status,
		"fingerprint": ver.fingerprint,
		"schema_version": ver.schema_version,
		"published_by": ver.published_by,
		"published_at": str(ver.published_at) if ver.published_at else None,
		"release_note": ver.release_note or "",
		"source_version": ver.source_version,
		"definition_json": _redact_graph_for_doc(flow_doc, ver.definition_json),
	}


def compare_versions(
	flow_id: str,
	from_version: int | str,
	to_version: int | str | None = None,
) -> dict:
	"""Compare two published versions, or compare ``from_version`` against current Draft when ``to_version`` is omitted or ``'draft'``."""
	flow_doc = _get_flow_doc(flow_id, "read")
	from_doc = _get_version_doc(flow_doc.name, from_version)
	from_graph = drop_webhook_secrets(_parse_json(from_doc.definition_json))

	if to_version is None or str(to_version).lower() == "draft":
		to_graph = drop_webhook_secrets(_parse_json(flow_doc.definition_json))
		to_label = "draft"
	else:
		to_doc = _get_version_doc(flow_doc.name, to_version)
		to_graph = drop_webhook_secrets(_parse_json(to_doc.definition_json))
		to_label = to_doc.version_no

	diff = diff_flow_graphs(from_graph, to_graph)
	return {
		"flow_id": flow_doc.flow_id,
		"from_version": from_doc.version_no,
		"to_version": to_label,
		"diff": diff,
	}


def restore_version(flow_id: str, version: int | str, release_note: str | None = None) -> dict:
	"""Safely restore an older published version into Draft (never mutates historical versions)."""
	flow_doc = _get_flow_doc(flow_id, "write")
	ver_doc = _get_version_doc(flow_doc.name, version)

	restored_graph = _parse_json(ver_doc.definition_json)
	current_graph = _parse_json(flow_doc.definition_json)
	restored_graph = _preserve_live_webhook_secrets(restored_graph, current_graph)
	restored_json = json.dumps(restored_graph)

	if is_app_flow(flow_id) and not is_privileged():
		save_app_draft(flow_doc, restored_json)
	else:
		flow_doc.definition_json = restored_json
		flow_doc.status = "Draft"
		flow_doc.live_send = 0
		if release_note:
			flow_doc.flags.release_note = release_note
		flow_doc.flags.source_version = ver_doc.version_no
		flow_doc.save()

	from huf.ai.flow.triggers import clear_trigger_cache

	clear_trigger_cache()
	return {
		"flow_id": flow_doc.flow_id,
		"status": flow_doc.status,
		"version": flow_doc.version,
		"restored_from_version": ver_doc.version_no,
		"definition_json": definition_for_user(flow_doc),
	}
