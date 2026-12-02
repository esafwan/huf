"""Tests added by the mutation audit (Track-Item: AUDIT-MUT-4): L14 embedding size and L15 Pinecone host."""

import ast
import json
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import frappe

from huf.ai.knowledge import search_note as sn
from huf.ai.knowledge.backends.pinecone_backend import PineconeBackend
from huf.ai.knowledge.embedding_dimensions import (
	apply_embedding_size,
	check_embedding_dimensions,
	supports_dimensions,
)
from huf.ai.knowledge.library.pinecone_host import normalize_pinecone_host
from huf.ai.knowledge.tests.test_pinecone_host import FakePinecone

KNOWLEDGE = Path(__file__).resolve().parents[1]
DOCTYPE = KNOWLEDGE.parents[1] / "huf" / "doctype" / "knowledge_source"
BACKENDS = (
	"faiss_backend", "llamaindex_base", "redis_backend", "sqlite_hybrid",
	"sqlite_vec_backend", "weaviate_backend", "zvec_backend",
)


def _embedding_calls(path: Path):
	tree = ast.parse(path.read_text())
	for node in ast.walk(tree):
		if isinstance(node, ast.Call) and getattr(node.func, "id", None) in ("get_embedding", "get_embeddings"):
			yield node


class TestEmbeddingSizeReachesEveryEmbeddingCall(unittest.TestCase):
	"""Every backend call that embeds text must forward the chosen size (static contract)."""

	def test_backend_calls_pass_dimensions(self):
		for name in BACKENDS:
			calls = list(_embedding_calls(KNOWLEDGE / "backends" / f"{name}.py"))
			self.assertTrue(calls, name)
			for call in calls:
				self.assertIn("dimensions", [k.arg for k in call.keywords], f"{name}:{call.lineno}")

	def test_ingest_and_search_both_covered(self):
		for name in ("faiss_backend", "redis_backend", "sqlite_hybrid", "sqlite_vec_backend", "zvec_backend", "llamaindex_base"):
			funcs = {c.func.id for c in _embedding_calls(KNOWLEDGE / "backends" / f"{name}.py")}
			self.assertEqual(funcs, {"get_embedding", "get_embeddings"}, name)

	def test_test_connection_probe_passes_dimensions(self):
		calls = list(_embedding_calls(DOCTYPE / "knowledge_source.py"))
		self.assertEqual(len(calls), 1)
		self.assertIn("dimensions", [k.arg for k in calls[0].keywords])


class TestEmbeddingSizeRules(unittest.TestCase):
	def setUp(self):
		self._flags = getattr(frappe.local, "flags", None)
		frappe.local.flags = frappe._dict()
		self._log = getattr(frappe.local, "message_log", None)
		frappe.local.message_log = []

	def tearDown(self):
		frappe.local.flags = self._flags
		frappe.local.message_log = self._log

	def test_model_match_is_case_insensitive(self):
		self.assertTrue(supports_dimensions("OpenAI/Text-Embedding-3-Small"))

	def test_negative_size_is_rejected(self):
		self.assertIn("positive", check_embedding_dimensions("openai/text-embedding-3-small", -5))

	def test_apply_follows_size_and_throws_on_unsupported(self):
		doc = frappe._dict(embedding_model="gemini/gemini-embedding-001", embedding_dimensions=768, vector_dimension=3072)
		apply_embedding_size(doc)
		self.assertEqual(doc.vector_dimension, 768)
		doc = frappe._dict(embedding_model="gemini/gemini-embedding-001", embedding_dimensions=0, vector_dimension=3072)
		apply_embedding_size(doc)
		self.assertEqual(doc.vector_dimension, 3072)
		bad = frappe._dict(embedding_model="openai/text-embedding-ada-002", embedding_dimensions=512, vector_dimension=1536)
		with self.assertRaises(frappe.ValidationError):
			apply_embedding_size(bad)
		self.assertEqual(bad.vector_dimension, 1536)


class TestSearchNotePersistence(unittest.TestCase):
	def _run(self, *, exists=True, current=None, note="n", set_raises=False):
		db = MagicMock()
		db.exists.return_value = exists
		db.get_value.return_value = current
		if set_raises:
			db.set_value.side_effect = RuntimeError("boom")
		with patch.object(sn.frappe, "db", db), patch.object(sn.frappe, "logger", return_value=MagicMock()):
			sn.set_search_note("KS", note)
		return db

	def test_writes_when_changed_without_touching_modified(self):
		db = self._run(current=None, note="n")
		db.set_value.assert_called_once_with("Knowledge Source", "KS", "search_note", "n", update_modified=False)

	def test_clear_writes_empty_string(self):
		db = self._run(current="old", note=None)
		self.assertEqual(db.set_value.call_args.args[3], "")

	def test_unchanged_is_not_rewritten(self):
		self._run(current="n", note="n").set_value.assert_not_called()

	def test_missing_source_or_name_is_skipped(self):
		self._run(exists=False).set_value.assert_not_called()
		db = MagicMock()
		with patch.object(sn.frappe, "db", db):
			sn.set_search_note(None, "n")
			sn.set_search_note("", "n")
		db.exists.assert_not_called()

	def test_never_raises(self):
		self._run(set_raises=True)

	def test_note_names_the_dimension(self):
		self.assertIn("3072", sn.exact_scan_note(3072))


class TestKnowledgeSourceSizeWiring(unittest.TestCase):
	def test_validate_vector_settings_applies_size(self):
		from huf.huf.doctype.knowledge_source.knowledge_source import KnowledgeSource

		doc = frappe._dict(
			knowledge_type="sqlite_vec", embedding_model="gemini/gemini-embedding-001",
			embedding_dimensions=768, vector_dimension=3072,
		)
		KnowledgeSource.validate_vector_settings(doc)
		self.assertEqual(doc.vector_dimension, 768)

	def _warn(self, old_size, new_size):
		from huf.huf.doctype.knowledge_source.knowledge_source import KnowledgeSource

		old = {"embedding_model": "m", "embedding_provider": "p", "embedding_dimensions": old_size}
		doc = frappe._dict(
			name="KS", total_chunks=5, embedding_model="m", embedding_provider="p", embedding_dimensions=new_size,
			is_new=lambda: False,
		)
		db = MagicMock()
		db.get_value.side_effect = lambda dt, n, f: old[f]
		# Swap frappe.local.db by hand: patch.object on the werkzeug Local deletes ``db`` on exit
		# (it is not in the instance __dict__), which unbinds the site for every later test.
		saved = getattr(frappe.local, "db", None)
		frappe.local.db = db
		try:
			with patch("frappe.msgprint") as mp:
				KnowledgeSource._warn_if_embedding_changed(doc)
		finally:
			frappe.local.db = saved
		return mp

	def test_size_change_warns_to_rebuild(self):
		self._warn(None, 768).assert_called_once()
		self._warn(768, 256).assert_called_once()

	def test_same_size_does_not_warn(self):
		self._warn(768, 768).assert_not_called()
		self._warn(0, None).assert_not_called()


class TestDoctypeFields(unittest.TestCase):
	def setUp(self):
		meta = json.loads((DOCTYPE / "knowledge_source.json").read_text())
		self.meta = meta
		self.fields = {f["fieldname"]: f for f in meta["fields"]}

	def test_fields_are_ordered_and_defined(self):
		for name in ("embedding_dimensions", "search_note"):
			self.assertIn(name, self.meta["field_order"])
			self.assertIn(name, self.fields)

	def test_search_note_is_read_only(self):
		self.assertEqual(self.fields["search_note"].get("read_only"), 1)

	def test_size_is_non_negative_and_offered_for_pinecone(self):
		f = self.fields["embedding_dimensions"]
		self.assertEqual(f.get("non_negative"), 1)
		self.assertIn("'pinecone'", f["depends_on"])
		self.assertIn("'pgvector'", f["depends_on"])


class TestPineconeHostGaps(unittest.TestCase):
	def setUp(self):
		self._flags = getattr(frappe.local, "flags", None)
		frappe.local.flags = frappe._dict()
		self._log = getattr(frappe.local, "message_log", None)
		frappe.local.message_log = []

	def tearDown(self):
		frappe.local.flags = self._flags
		frappe.local.message_log = self._log

	def test_ipv6_literal_is_accepted(self):
		self.assertEqual(normalize_pinecone_host("[::1]:5080"), "https://[::1]:5080")
		self.assertEqual(normalize_pinecone_host("http://[::1]:5080"), "http://[::1]:5080")

	def test_port_bounds_are_inclusive(self):
		self.assertEqual(normalize_pinecone_host("x.com:1"), "https://x.com:1")
		self.assertEqual(normalize_pinecone_host("x.com:65535"), "https://x.com:65535")

	def test_leading_slash_host_is_rejected(self):
		with self.assertRaises(frappe.ValidationError):
			normalize_pinecone_host("/x.com")

	def test_backend_starts_without_host_and_cloud_default_is_empty(self):
		self.assertIsNone(PineconeBackend().host)
		entry = next(e for e in PineconeBackend.get_advanced_config_schema() if e["key"] == "pinecone_host")
		self.assertEqual(entry["default"], "")

	def test_index_falls_back_to_control_host_when_describe_has_no_host(self):
		class NoHost(FakePinecone):
			def describe_index(self, name):
				return frappe._dict(dimension=1536)

		from huf.ai.knowledge.backends import pinecone_backend as pb

		FakePinecone.instances = []
		b = PineconeBackend()
		b.knowledge_source = "ks"
		b.config = {
			"pinecone_api_key": "k", "pinecone_index_name": "huf-test", "vector_dimension": 1536,
			"pinecone_host": "http://localhost:5080", "pinecone_namespace": "ns",
		}
		with (
			patch.object(pb, "Pinecone", NoHost, create=True),
			patch.object(pb, "PineconeVectorStore", MagicMock(), create=True),
			patch.object(pb.frappe, "logger", MagicMock()),
		):
			b._validate_config()
			b._create_vector_store()
		self.assertEqual(FakePinecone.instances[0].index_kwargs["host"], "http://localhost:5080")
