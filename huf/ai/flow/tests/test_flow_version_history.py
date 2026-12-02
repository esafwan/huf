"""Unit tests for Flow Version immutability, snapshot-on-republish, redaction, diffing, restore, and guards."""

from __future__ import annotations

import ast
import inspect
import json
import textwrap
import unittest
from types import SimpleNamespace
from unittest import mock

import frappe

from huf.ai.flow.versions import api as versions_api
from huf.ai.flow.versions import service as versions_service
from huf.huf.doctype.flow_version.flow_version import SERVER_FLAG, FlowVersion


def _graph(prompt: str = "hello", secret: str | None = None) -> dict:
	trigger_cfg = {"secret": secret} if secret else {}
	return {
		"schema_version": "1.0.0",
		"profile": "flow",
		"fingerprint": "0" * 64,
		"entry": "t1",
		"nodes": [
			{"id": "t1", "type": "trigger.webhook", "config": trigger_cfg, "_sample": {"body": "x"}, "next": "a1"},
			{"id": "a1", "type": "agent.run", "config": {"prompt": prompt}, "next": "e1"},
			{"id": "e1", "type": "end"},
		],
	}


class _FakeDoc:
	def __init__(self, **kwargs):
		self.flags = SimpleNamespace()
		self._new = kwargs.pop("_new", False)
		self._before = kwargs.pop("_before", None)
		for k, v in kwargs.items():
			setattr(self, k, v)

	def is_new(self):
		return self._new

	def get_doc_before_save(self):
		return self._before

	def get(self, key, default=None):
		return getattr(self, key, default)


def _fake_throw(msg, exc=Exception, **kwargs):
	raise exc(msg)


class TestFlowVersionImmutability(unittest.TestCase):
	def setUp(self):
		self._patches = [
			mock.patch.object(frappe, "flags", frappe._dict()),
			mock.patch.object(frappe, "throw", side_effect=_fake_throw),
			mock.patch("huf.huf.doctype.flow_version.flow_version._", side_effect=lambda s: s),
		]
		for p in self._patches:
			p.start()

	def tearDown(self):
		for p in reversed(self._patches):
			p.stop()

	def test_new_requires_server_flag(self):
		doc = _FakeDoc(_new=True, flow_definition="f1", version_no=1)
		with self.assertRaises(frappe.PermissionError):
			FlowVersion.validate(doc)

		doc.flags = SimpleNamespace(**{SERVER_FLAG: True})
		FlowVersion.validate(doc)  # should not raise

	def test_immutable_fields_cannot_change(self):
		before = _FakeDoc(
			flow_definition="f1",
			version_no=1,
			status="Published",
			fingerprint="abc",
			schema_version="1.0.0",
			published_by="Administrator",
			published_at="2026-01-01",
			release_note="v1",
			source_version=None,
			definition_json="{}",
		)
		doc = _FakeDoc(
			_before=before,
			flow_definition="f1",
			version_no=1,
			status="Published",
			fingerprint="abc",
			schema_version="1.0.0",
			published_by="Administrator",
			published_at="2026-01-01",
			release_note="tampered",
			source_version=None,
			definition_json="{}",
		)
		doc.flags = SimpleNamespace(**{SERVER_FLAG: True})
		with self.assertRaises(frappe.PermissionError):
			FlowVersion.validate(doc)

	def test_status_transition_requires_server_flag_and_valid_edge(self):
		base = dict(
			flow_definition="f1",
			version_no=1,
			fingerprint="abc",
			schema_version="1.0.0",
			published_by="Administrator",
			published_at="2026-01-01",
			release_note="v1",
			source_version=None,
			definition_json="{}",
		)
		before = _FakeDoc(status="Published", **base)
		doc = _FakeDoc(_before=before, status="Superseded", **base)

		# Without server flag -> refused
		with self.assertRaises(frappe.PermissionError):
			FlowVersion.validate(doc)

		# With server flag -> allowed
		doc.flags = SimpleNamespace(**{SERVER_FLAG: True})
		FlowVersion.validate(doc)

		# Invalid transition Superseded -> Published -> refused even with server flag
		before2 = _FakeDoc(status="Superseded", **base)
		doc2 = _FakeDoc(_before=before2, status="Published", **base)
		doc2.flags = SimpleNamespace(**{SERVER_FLAG: True})
		with self.assertRaises(frappe.PermissionError):
			FlowVersion.validate(doc2)

	def test_trash_and_rename_guards(self):
		doc = _FakeDoc()
		with self.assertRaises(frappe.PermissionError):
			FlowVersion.on_trash(doc)
		doc.flags = SimpleNamespace(**{SERVER_FLAG: True})
		FlowVersion.on_trash(doc)  # allowed on cascade

		with self.assertRaises(frappe.PermissionError):
			FlowVersion.before_rename(doc, "FV-00001", "FV-00002")

	def test_db_set_guards(self):
		doc = _FakeDoc(status="Published")
		with self.assertRaises(frappe.PermissionError):
			FlowVersion.db_set(doc, "status", "Superseded")
		doc.flags = SimpleNamespace(**{SERVER_FLAG: True})
		with self.assertRaises(frappe.PermissionError):
			FlowVersion.db_set(doc, "release_note", "hacked")
		doc2 = _FakeDoc(status="Superseded")
		doc2.flags = SimpleNamespace(**{SERVER_FLAG: True})
		with self.assertRaises(frappe.PermissionError):
			FlowVersion.db_set(doc2, "status", "Published")


class TestFlowVersionService(unittest.TestCase):
	def test_sanitized_snapshot_strips_secrets_and_samples(self):
		g = _graph("hi", secret="super-secret-token")
		clean, clean_json, fp = versions_service._sanitized_snapshot(g)
		self.assertNotIn("super-secret-token", clean_json)
		self.assertNotIn("_sample", clean_json)
		self.assertTrue(fp)
		# Changing only secret yields identical clean snapshot & fingerprint
		_, _, fp2 = versions_service._sanitized_snapshot(_graph("hi", secret="other-secret"))
		self.assertEqual(fp, fp2)

	def test_create_published_version_deduplicates_and_supersedes(self):
		flow_doc = _FakeDoc(
			name="flow-1",
			flow_id="flow-1",
			status="Active",
			schema_version="1.0.0",
			definition_json=json.dumps(_graph("v1", secret="s1")),
		)
		flow_doc.flags.release_note = "Initial release"
		flow_doc.flags.published_by = "alice@example.com"

		_, _, expected_fp = versions_service._sanitized_snapshot(flow_doc.definition_json)

		with (
			mock.patch.object(frappe, "flags", frappe._dict()),
			mock.patch.object(frappe, "get_all", return_value=[{"name": "FV-00001", "version_no": 1, "fingerprint": expected_fp}]),
		):
			res = versions_service.create_published_version(flow_doc)
			self.assertIsNone(res)

		# Case 2: new fingerprint -> supersedes old, inserts v2
		prev_ver = mock.MagicMock()
		prev_ver.flags = frappe._dict()
		inserted_payloads = []

		def fake_get_doc(*args):
			if len(args) == 2 and args[0] == "Flow Version":
				return prev_ver
			payload = args[0]
			inserted_payloads.append(payload)
			m = mock.MagicMock()
			m.flags = frappe._dict()
			return m

		fake_db = mock.MagicMock()
		fake_db.sql.return_value = [[1]]
		with (
			mock.patch.object(frappe, "flags", frappe._dict()),
			mock.patch.object(versions_service, "now_datetime", return_value="2026-12-01 00:00:00"),
			mock.patch.object(frappe, "get_all", return_value=[{"name": "FV-00001", "version_no": 1, "fingerprint": "old-fp"}]),
			mock.patch.object(frappe, "db", fake_db),
			mock.patch.object(frappe, "get_doc", side_effect=fake_get_doc),
		):
			versions_service.create_published_version(flow_doc)

		self.assertEqual(prev_ver.status, "Superseded")
		prev_ver.save.assert_called_once_with(ignore_permissions=True)
		self.assertEqual(len(inserted_payloads), 1)
		p = inserted_payloads[0]
		self.assertEqual(p["version_no"], 2)
		self.assertEqual(p["status"], "Published")
		self.assertEqual(p["release_note"], "Initial release")
		self.assertEqual(p["published_by"], "alice@example.com")
		self.assertNotIn("s1", p["definition_json"])

	def test_compare_versions_redacts_before_diffing(self):
		flow_doc = _FakeDoc(
			name="flow-1",
			flow_id="flow-1",
			status="Active",
			definition_json=json.dumps(_graph("v1", secret="live-secret")),
		)
		# Stored Flow Version snapshots already have webhook secrets stripped
		v1 = _FakeDoc(name="FV-00001", version_no=1, definition_json=json.dumps(_graph("v1")))

		for see_secrets in (False, True):
			with (
				mock.patch.object(versions_service, "_get_flow_doc", return_value=flow_doc),
				mock.patch.object(versions_service, "_get_version_doc", return_value=v1),
				mock.patch.object(versions_service, "can_see_secrets", return_value=see_secrets),
			):
				res = versions_service.compare_versions("flow-1", 1, "draft")

			self.assertEqual(res["to_version"], "draft")
			dumped = json.dumps(res)
			self.assertNotIn("live-secret", dumped)
			self.assertTrue(res["diff"]["summary"]["identical"], f"expected identical diff when see_secrets={see_secrets}")

	def test_has_permission_accepts_docname_string(self):
		from huf.huf.doctype.flow_version.flow_version import has_permission

		fake_db = mock.MagicMock()
		fake_db.get_value.side_effect = ["flow-1", {"is_system": 0, "owner_app": ""}]
		with (
			mock.patch.object(frappe, "get_roles", return_value=["Huf Manager"]),
			mock.patch.object(frappe, "db", fake_db),
		):
			self.assertTrue(has_permission("FV-00001", "read", user="mgr@example.com"))

	def test_restore_version_sets_draft_and_preserves_live_webhook_secret(self):
		flow_doc = mock.MagicMock()
		flow_doc.name = "flow-1"
		flow_doc.flow_id = "flow-1"
		flow_doc.status = "Active"
		flow_doc.version = 5
		flow_doc.definition_json = json.dumps(_graph("current", secret="current-live-secret"))
		flow_doc.flags = SimpleNamespace()

		ver_doc = _FakeDoc(
			name="FV-00001",
			version_no=1,
			definition_json=json.dumps(_graph("restored-v1")),  # no secret in snapshot
		)

		with (
			mock.patch.object(versions_service, "_get_flow_doc", return_value=flow_doc),
			mock.patch.object(versions_service, "_get_version_doc", return_value=ver_doc),
			mock.patch.object(versions_service, "is_app_flow", return_value=False),
			mock.patch("huf.ai.flow.triggers.clear_trigger_cache"),
			mock.patch.object(versions_service, "definition_for_user", return_value={"ok": True}),
		):
			res = versions_service.restore_version("flow-1", 1)

		self.assertEqual(flow_doc.status, "Draft")
		self.assertEqual(flow_doc.live_send, 0)
		flow_doc.save.assert_called_once_with()  # normal save, no ignore_permissions/ignore_validate
		saved_graph = json.loads(flow_doc.definition_json)
		webhook_node = [n for n in saved_graph["nodes"] if n["id"] == "t1"][0]
		self.assertEqual(webhook_node["config"]["secret"], "current-live-secret")
		self.assertEqual(res["restored_from_version"], 1)

	def test_all_whitelisted_apis_call_guard_flow_first(self):
		for name in ("list_flow_versions", "get_flow_version", "compare_flow_versions", "restore_flow_version"):
			fn = getattr(versions_api, name)
			tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
			func_def = tree.body[0]
			# stmt[0] is docstring, stmt[1] is import, stmt[2] is guard_flow(...)
			calls = [
				n.func.id
				for n in ast.walk(func_def)
				if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
			]
			self.assertIn("guard_flow", calls, f"{name} must call guard_flow")
			self.assertEqual(calls[0], "guard_flow", f"{name} must call guard_flow before any other call")


if __name__ == "__main__":
	unittest.main()
