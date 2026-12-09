"""Regression tests for generic CRUD tool handlers used by Data Table tools (mocked, no site data needed)."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from huf.ai.handlers import crud

CTX = {"conversation_id": "c1", "agent_run_id": "r1", "agent_name": "a", "call_id": "call_1__thought__x"}


def _meta():
	fields = {"qty": SimpleNamespace(fieldtype="Int"), "title": SimpleNamespace(fieldtype="Data")}
	m = MagicMock()
	m.get_field.side_effect = fields.get
	return m


class TestDataTableToolHandlers(unittest.TestCase):
	def setUp(self):
		for target, kw in (
			("huf.ai.handlers.crud._check_doctype_allowed", {"return_value": (None, None)}),
			("huf.ai.handlers.crud.commit_if_background", {}),
			("huf.ai.handlers.crud.frappe.get_meta", {"return_value": _meta()}),
		):
			p = patch(target, **kw)
			p.start()
			self.addCleanup(p.stop)

	def test_update_strips_internal_keys(self):
		doc = MagicMock(modified="m", title="T")
		doc.name = "X1"
		with patch("huf.ai.handlers.crud.frappe.db", MagicMock(**{"exists.return_value": True})), \
			patch("huf.ai.handlers.crud.frappe.has_permission", return_value=True), \
			patch("huf.ai.handlers.crud.frappe.get_doc", return_value=doc):
			res = crud.handle_update_document(document_id="X1", reference_doctype="QA", title="T", **CTX)
		self.assertTrue(res["success"])
		self.assertEqual(set(res["result"]), {"name", "modified", "title"})
		set_keys = [c.args[0] for c in doc.set.call_args_list]
		self.assertEqual(set_keys, ["title"])

	def test_create_rejects_non_numeric_and_strips_ctx(self):
		with patch("huf.ai.handlers.crud.frappe.db", MagicMock(**{"exists.return_value": True})), \
			patch("huf.ai.handlers.crud.frappe.has_permission", return_value=True), \
			patch("huf.ai.handlers.crud.frappe.get_doc") as gd:
			res = crud.handle_create_document(reference_doctype="QA", qty="abc", **CTX)
			self.assertFalse(res["success"])
			self.assertIn("'qty' must be a number", res["error"])
			gd.assert_not_called()
			gd.return_value = MagicMock(creation="c")
			crud.handle_create_document(reference_doctype="QA", qty="5", **CTX)
			sent = gd.call_args.args[0]
			self.assertEqual(sent["qty"], "5")
			self.assertFalse(set(CTX) & set(sent))

	def test_update_rejects_non_numeric(self):
		with patch("huf.ai.handlers.crud.frappe.db", MagicMock(**{"exists.return_value": True})), \
			patch("huf.ai.handlers.crud.frappe.has_permission", return_value=True), \
			patch("huf.ai.handlers.crud.frappe.get_doc") as gd:
			res = crud.handle_update_document(document_id="X1", reference_doctype="QA", qty="abc")
		self.assertFalse(res["success"])
		gd.assert_not_called()

	def test_not_found_wording(self):
		with patch("huf.ai.handlers.crud.frappe.db", MagicMock(**{"exists.return_value": False})):
			res = crud.handle_update_document(document_id="99999", reference_doctype="QA", title="x")
		self.assertIn("No QA record with id '99999' exists", res["error"])

	def test_create_keeps_context_named_real_field(self):
		fields = {"agent_name": SimpleNamespace(fieldtype="Data")}
		meta = MagicMock()
		meta.get_field.side_effect = fields.get
		with patch("huf.ai.handlers.crud.frappe.get_meta", return_value=meta), \
			patch("huf.ai.handlers.crud.frappe.db", MagicMock(**{"exists.return_value": True})), \
			patch("huf.ai.handlers.crud.frappe.has_permission", return_value=True), \
			patch("huf.ai.handlers.crud.frappe.get_doc") as gd:
			gd.return_value = MagicMock(creation="c")
			crud.handle_create_document(reference_doctype="Agent", agent_name="Sales Bot", call_id="call_1")
		sent = gd.call_args.args[0]
		self.assertEqual(sent["agent_name"], "Sales Bot")
		self.assertNotIn("call_id", sent)

	def _agent_meta(self):
		fields = {"agent_name": SimpleNamespace(fieldtype="Data"), "description": SimpleNamespace(fieldtype="Data")}
		meta = MagicMock()
		meta.get_field.side_effect = fields.get
		return meta

	def _merged(self, model_args):
		from huf.ai import sdk_tools

		ctx = {"agent_name": "Runner", "conversation_id": "c1", "agent_run_id": "r1"}
		return sdk_tools._merge_run_context(dict(model_args), ctx)

	def test_update_strips_harness_injected_agent_name_on_agent_doctype(self):
		doc = MagicMock(modified="m")
		doc.name = "Sales Bot"
		args = self._merged({"document_id": "Sales Bot", "reference_doctype": "Agent", "description": "d"})
		self.assertEqual(args["agent_name"], "Runner")
		with patch("huf.ai.handlers.crud.frappe.get_meta", return_value=self._agent_meta()), \
			patch("huf.ai.handlers.crud.frappe.db", MagicMock(**{"exists.return_value": True})), \
			patch("huf.ai.handlers.crud.frappe.has_permission", return_value=True), \
			patch("huf.ai.handlers.crud.frappe.get_doc", return_value=doc):
			crud.handle_update_document(**args)
		self.assertEqual([c.args[0] for c in doc.set.call_args_list], ["description"])

	def test_update_keeps_model_sent_agent_name(self):
		doc = MagicMock(modified="m")
		doc.name = "Sales Bot"
		args = self._merged({"document_id": "Sales Bot", "reference_doctype": "Agent", "agent_name": "Renamed"})
		with patch("huf.ai.handlers.crud.frappe.get_meta", return_value=self._agent_meta()), \
			patch("huf.ai.handlers.crud.frappe.db", MagicMock(**{"exists.return_value": True})), \
			patch("huf.ai.handlers.crud.frappe.has_permission", return_value=True), \
			patch("huf.ai.handlers.crud.frappe.get_doc", return_value=doc):
			crud.handle_update_document(**args)
		doc.set.assert_any_call("agent_name", "Renamed")

	def _create(self, model_args):
		args = self._merged(model_args)
		with patch("huf.ai.handlers.crud.frappe.get_meta", return_value=self._agent_meta()), \
			patch("huf.ai.handlers.crud.frappe.db", MagicMock(**{"exists.return_value": True})), \
			patch("huf.ai.handlers.crud.frappe.has_permission", return_value=True), \
			patch("huf.ai.handlers.crud.frappe.get_doc") as gd:
			gd.return_value = MagicMock(creation="c")
			crud.handle_create_document(**args)
		return gd.call_args.args[0]

	def test_create_doc_wrapper_keeps_model_agent_name(self):
		sent = self._create({"reference_doctype": "Agent", "doc": {"agent_name": "Sales Bot"}})
		self.assertEqual(sent["agent_name"], "Sales Bot")
		self.assertNotIn("_huf_injected_keys", sent)

	def test_create_doc_cannot_override_injected_marker(self):
		sent = self._create({"reference_doctype": "Agent", "doc": {"description": "d", "_huf_injected_keys": []}})
		self.assertNotIn("agent_name", sent)
		self.assertNotIn("_huf_injected_keys", sent)

	def test_update_data_cannot_carry_marker(self):
		doc = MagicMock(modified="m")
		doc.name = "X"
		with patch("huf.ai.handlers.crud.frappe.get_meta", return_value=self._agent_meta()), \
			patch("huf.ai.handlers.crud.frappe.db", MagicMock(**{"exists.return_value": True})), \
			patch("huf.ai.handlers.crud.frappe.has_permission", return_value=True), \
			patch("huf.ai.handlers.crud.frappe.get_doc", return_value=doc):
			crud.handle_update_document(document_id="X", reference_doctype="Agent",
				data={"description": "d", "agent_name": "N", "_huf_injected_keys": ["description"]})
		doc.set.assert_any_call("description", "d")
		for c in doc.set.call_args_list:
			self.assertNotEqual(c.args[0], "_huf_injected_keys")

	def test_create_does_not_fill_agent_name_from_harness(self):
		args = self._merged({"reference_doctype": "Agent", "description": "d"})
		with patch("huf.ai.handlers.crud.frappe.get_meta", return_value=self._agent_meta()), \
			patch("huf.ai.handlers.crud.frappe.db", MagicMock(**{"exists.return_value": True})), \
			patch("huf.ai.handlers.crud.frappe.has_permission", return_value=True), \
			patch("huf.ai.handlers.crud.frappe.get_doc") as gd:
			gd.return_value = MagicMock(creation="c")
			crud.handle_create_document(**args)
		sent = gd.call_args.args[0]
		self.assertNotIn("agent_name", sent)
		self.assertNotIn("_huf_injected_keys", sent)
