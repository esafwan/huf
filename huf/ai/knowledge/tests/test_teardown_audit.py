"""Mutation-audit backfill for delete safety (Track-Item: AUDIT-MUT-1).

Pins the teardown, cleanup and per-backend destroy behaviours the lane tests exercised only
through one happy path. Pure unit tests: no site data is read or written.
"""

import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe

from huf.ai.knowledge.backends import storage_cleanup
from huf.ai.knowledge.ingestion import teardown


class TestStorageCleanup(unittest.TestCase):
	def setUp(self):
		self.tmp = tempfile.mkdtemp()
		self.addCleanup(storage_cleanup.remove_path, self.tmp)

	def _p(self, name):
		return os.path.join(self.tmp, name)

	def test_empty_or_missing_path_is_a_noop_returning_false(self):
		self.assertFalse(storage_cleanup.remove_path(None))
		self.assertFalse(storage_cleanup.remove_path(""))
		self.assertFalse(storage_cleanup.remove_path(self._p("missing")))

	def test_removes_file_and_reports_true(self):
		open(self._p("f"), "w").close()
		self.assertTrue(storage_cleanup.remove_path(self._p("f")))
		self.assertFalse(os.path.lexists(self._p("f")))

	def test_symlink_to_directory_removes_link_not_target(self):
		target = self._p("target")
		os.makedirs(target)
		open(os.path.join(target, "keep"), "w").close()
		os.symlink(target, self._p("link"))
		self.assertTrue(storage_cleanup.remove_path(self._p("link")))
		self.assertFalse(os.path.lexists(self._p("link")))
		self.assertTrue(os.path.exists(os.path.join(target, "keep")), "link target must survive")

	def test_dangling_symlink_is_removed(self):
		os.symlink(self._p("gone"), self._p("dangling"))
		self.assertTrue(storage_cleanup.remove_path(self._p("dangling")))
		self.assertFalse(os.path.lexists(self._p("dangling")))

	def test_sqlite_files_report_true_when_only_a_side_file_existed(self):
		db = self._p("x.sqlite3")
		open(db + "-wal", "w").close()
		self.assertTrue(storage_cleanup.remove_sqlite_files(db))
		self.assertFalse(storage_cleanup.remove_sqlite_files(db))
		self.assertFalse(storage_cleanup.remove_sqlite_files(None))

	def test_none_db_path_never_touches_files_named_none(self):
		cwd = os.getcwd()
		os.chdir(self.tmp)
		try:
			open("None", "w").close()
			storage_cleanup.remove_sqlite_files(None)
			self.assertTrue(os.path.exists("None"))
		finally:
			os.chdir(cwd)

	def test_sqlite_journal_side_file_is_removed(self):
		db = self._p("y.sqlite3")
		for suffix in ("", "-wal", "-shm", "-journal"):
			open(db + suffix, "w").close()
		storage_cleanup.remove_sqlite_files(db)
		self.assertEqual(os.listdir(self.tmp), [])

	def test_destroy_paths_removes_and_resets_handle(self):
		backend = SimpleNamespace(collection=object(), _initialized=True)
		open(self._p("z"), "w").close()
		storage_cleanup.destroy_paths(backend, self._p("z"), None)
		self.assertFalse(os.path.exists(self._p("z")))
		self.assertIsNone(backend.collection)
		self.assertFalse(backend._initialized)


class TestBackendDestroyEdges(unittest.TestCase):
	def test_chroma_error_dropping_collection_is_logged_and_dir_still_removed(self):
		from huf.ai.knowledge.backends.chroma_backend import ChromaBackend

		d = tempfile.mkdtemp()
		b = ChromaBackend()
		b.config = {"persist_directory": d}
		b.client = MagicMock()
		b.client.delete_collection.side_effect = RuntimeError("server down")
		b.collection = MagicMock()
		b.collection.name = "huf_x"
		b._initialized = True
		b.destroy()
		self.assertFalse(os.path.exists(d))
		self.assertIsNone(b.collection)
		self.assertFalse(b._initialized)

	def test_chroma_resets_handle_after_destroy(self):
		from huf.ai.knowledge.backends.chroma_backend import ChromaBackend

		b = ChromaBackend()
		b.config = {}
		b.client = MagicMock()
		b.collection = MagicMock()
		b._initialized = True
		b.destroy()
		self.assertIsNone(b.collection)
		self.assertFalse(b._initialized)

	def test_faiss_resets_in_memory_state(self):
		from huf.ai.knowledge.backends.faiss_backend import FaissBackend

		b = FaissBackend()
		b.persist_dir = os.path.join(tempfile.mkdtemp(), "idx")
		b._chunk_store = {"0": {"text": "secret"}}
		b._initialized = True
		b.destroy()
		self.assertEqual(b._chunk_store, {})
		self.assertFalse(b._initialized)

	def test_redis_destroy_without_index_is_a_noop(self):
		from huf.ai.knowledge.backends.redis_backend import RedisBackend

		b = RedisBackend()
		b.index = None
		b.destroy()


class TestTeardownPaths(unittest.TestCase):
	def setUp(self):
		self.base = tempfile.mkdtemp()
		self.addCleanup(storage_cleanup.remove_path, self.base)
		os.makedirs(os.path.join(self.base, "knowledge"))
		patcher = patch.object(teardown, "get_files_path", return_value=self.base)
		patcher.start()
		self.addCleanup(patcher.stop)
		self.kdir = os.path.join(self.base, "knowledge")

	def _touch(self, name, directory=False):
		p = os.path.join(self.kdir, name)
		os.makedirs(p) if directory else open(p, "w").close()
		return p

	def test_local_paths_cover_faiss_chroma_and_zvec(self):
		got = teardown._local_paths("My Source")
		safe = frappe.scrub("My Source")
		self.assertEqual(
			[os.path.basename(p) for p in got], [f"{safe}_faiss", f"{safe}_chroma", f"{safe}.zvec"]
		)

	def test_safety_net_removes_chroma_zvec_and_sqlite_even_if_backend_cannot_open(self):
		safe = frappe.scrub("Src A")
		paths = [self._touch(f"{safe}_chroma", True), self._touch(f"{safe}.zvec", True), self._touch(f"{safe}.sqlite3")]
		failures = teardown.run_teardown({"name": "Src A", "knowledge_type": "chroma", "config": None})
		self.assertEqual(failures, [])
		for p in paths:
			self.assertFalse(os.path.exists(p), p)

	def test_backend_step_needs_config_and_type(self):
		with patch("huf.ai.knowledge.backends.get_backend") as gb:
			teardown.run_teardown({"name": "S", "knowledge_type": "chroma", "config": None})
			teardown.run_teardown({"name": "S", "knowledge_type": None, "config": {}})
		gb.assert_not_called()

	def test_backend_is_initialized_with_the_snapshot_config_then_destroyed(self):
		backend = MagicMock()
		with patch("huf.ai.knowledge.backends.get_backend", return_value=lambda: backend):
			teardown.run_teardown({"name": "S", "knowledge_type": "weaviate", "config": {"h": 1}})
		backend.initialize.assert_called_once_with("S", {"h": 1})
		backend.destroy.assert_called_once()

	def test_failures_are_reported_for_backend_and_files(self):
		backend = MagicMock()
		backend.destroy.side_effect = RuntimeError("down")
		with patch("huf.ai.knowledge.backends.get_backend", return_value=lambda: backend), patch(
			"frappe.log_error"
		), patch.object(teardown, "remove_sqlite_files", side_effect=OSError("disk")):
			failures = teardown.run_teardown({"name": "S", "knowledge_type": "weaviate", "config": {}})
		self.assertEqual(len(failures), 2)
		self.assertTrue(failures[0].startswith("backend: ") and "down" in failures[0])
		self.assertTrue(failures[1].startswith("files: ") and "disk" in failures[1])

	def test_log_failure_never_raises(self):
		with patch("frappe.log_error", side_effect=RuntimeError("log broken")):
			teardown._log_failure("S", "backend", ValueError("x"))

	def test_snapshot_tolerates_unavailable_config(self):
		src = SimpleNamespace(name="S", knowledge_type="faiss")
		with patch("huf.ai.knowledge.indexer._build_backend_config", side_effect=RuntimeError("no secret")):
			snap = teardown.snapshot_teardown(src)
		self.assertEqual(snap, {"name": "S", "knowledge_type": "faiss", "config": None})


class TestTeardownRename(unittest.TestCase):
	def setUp(self):
		self.base = tempfile.mkdtemp()
		self.addCleanup(storage_cleanup.remove_path, self.base)
		self.kdir = os.path.join(self.base, "knowledge")
		os.makedirs(self.kdir)
		patcher = patch.object(teardown, "get_files_path", return_value=self.base)
		patcher.start()
		self.addCleanup(patcher.stop)

	def _make(self, name, directory=False):
		p = os.path.join(self.kdir, name)
		os.makedirs(p) if directory else open(p, "w").close()

	def test_every_local_artifact_follows_the_rename(self):
		self._make("old_chroma", True)
		self._make("old.zvec", True)
		for suffix in ("", "-wal", "-shm", "-journal"):
			self._make(f"old.sqlite3{suffix}")
		teardown.rename_local_storage("old", "new")
		self.assertEqual(
			sorted(os.listdir(self.kdir)),
			sorted(["new_chroma", "new.zvec", "new.sqlite3", "new.sqlite3-wal", "new.sqlite3-shm", "new.sqlite3-journal"]),
		)

	def test_existing_destination_is_never_overwritten(self):
		self._make("old.sqlite3")
		self._make("new.sqlite3")
		with open(os.path.join(self.kdir, "new.sqlite3"), "w") as fh:
			fh.write("keep")
		teardown.rename_local_storage("old", "new")
		self.assertTrue(os.path.exists(os.path.join(self.kdir, "old.sqlite3")))
		with open(os.path.join(self.kdir, "new.sqlite3")) as fh:
			self.assertEqual(fh.read(), "keep")

	def test_os_error_is_logged_and_does_not_raise(self):
		self._make("old.sqlite3")
		with patch("os.rename", side_effect=OSError("busy")), patch.object(teardown, "_log_failure") as log:
			teardown.rename_local_storage("old", "new")
		log.assert_called_once()
		self.assertEqual(log.call_args[0][:2], ("old", "rename"))


class TestTeardownRecords(unittest.TestCase):
	def test_delete_dependents_deletes_exactly_this_sources_rows(self):
		with patch.object(teardown.frappe, "db", MagicMock()) as db:
			teardown.delete_dependents("KS-1")
		self.assertEqual(
			[c.args for c in db.delete.call_args_list],
			[
				("Knowledge Input", {"knowledge_source": "KS-1"}),
				("Knowledge Ingestion", {"knowledge_source": "KS-1"}),
				("Knowledge Retrieval Log", {"knowledge_source": "KS-1"}),
			],
		)

	def test_delete_index_file_without_attachment_touches_nothing(self):
		with patch("frappe.get_doc") as get_doc:
			teardown.delete_index_file(SimpleNamespace(sqlite_file=None))
		get_doc.assert_not_called()

	def test_delete_index_file_deletes_the_attached_file_as_system(self):
		file_doc = MagicMock()
		with patch("frappe.get_doc", return_value=file_doc) as get_doc:
			teardown.delete_index_file(SimpleNamespace(sqlite_file="/private/files/x.sqlite3"))
		get_doc.assert_called_once_with("File", {"file_url": "/private/files/x.sqlite3"})
		file_doc.delete.assert_called_once_with(ignore_permissions=True)


class TestControllerLifecycle(unittest.TestCase):
	def _doc(self, snapshot=None):
		from huf.huf.doctype.knowledge_source.knowledge_source import KnowledgeSource

		doc = KnowledgeSource.__new__(KnowledgeSource)
		doc.name = "KS-1"
		doc.flags = frappe._dict(teardown_snapshot=snapshot) if snapshot else frappe._dict()
		return doc

	def test_after_delete_without_snapshot_still_cleans_records_but_skips_teardown(self):
		doc = self._doc()
		with patch.object(teardown, "delete_dependents") as dep, patch.object(
			teardown, "delete_index_file"
		) as idx, patch.object(teardown, "run_teardown") as run:
			doc.after_delete()
		dep.assert_called_once_with("KS-1")
		idx.assert_called_once_with(doc)
		run.assert_not_called()

	def test_after_delete_runs_teardown_with_the_snapshot(self):
		snap = {"name": "KS-1", "knowledge_type": "faiss", "config": {}}
		doc = self._doc(snap)
		with patch.object(teardown, "delete_dependents"), patch.object(teardown, "delete_index_file"), patch.object(
			teardown, "run_teardown"
		) as run:
			doc.after_delete()
		run.assert_called_once_with(snap)
