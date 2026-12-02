"""Mutation-audit backfill for the external-backend lane (Track-Item: AUDIT-MUT-1).

Covers read-only probe parameters, the admin allowlist message, the backend factory, Weaviate
scope handling with the real batch/page/overfetch sizes, and the search-failure bookkeeping.
"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe

from huf.ai.knowledge import retriever
from huf.ai.knowledge.api import connection
from huf.ai.knowledge.backends import weaviate_backend as wb
from huf.ai.knowledge.ingestion.backend_factory import open_backend
from huf.ai.knowledge.ranking import search_health
from huf.ai.knowledge.tests import test_search_failures as sf
from huf.ai.knowledge.tests import test_weaviate_scope as scope
from huf.huf.doctype.knowledge_source import knowledge_source as ks


class TestReadonlyProbeParameters(unittest.TestCase):
	def _weaviate(self, config):
		client = MagicMock()
		client.is_ready.return_value = True
		with patch("weaviate.connect_to_custom", return_value=client) as connect, patch(
			"weaviate.auth.AuthApiKey", return_value="AUTH"
		) as auth:
			result = connection._readonly_probe("weaviate", config)
		return result, connect.call_args.kwargs, auth

	def test_weaviate_defaults_to_localhost_and_standard_ports(self):
		result, kw, auth = self._weaviate({})
		self.assertEqual(result, (True, "Healthy"))
		self.assertEqual(kw["http_host"], "localhost")
		self.assertEqual(kw["grpc_host"], "localhost")
		self.assertEqual((kw["http_port"], kw["grpc_port"]), (8080, 50051))
		self.assertNotIn("auth_credentials", kw)
		auth.assert_not_called()

	def test_weaviate_custom_ports_and_host_are_used(self):
		_r, kw, _a = self._weaviate({"weaviate_host": "wv.example.com", "weaviate_port": "9090", "weaviate_grpc_port": 9091})
		self.assertEqual((kw["http_host"], kw["grpc_host"]), ("wv.example.com", "wv.example.com"))
		self.assertEqual((kw["http_port"], kw["grpc_port"]), (9090, 9091))

	def test_weaviate_api_key_is_stripped_and_passed(self):
		_r, kw, auth = self._weaviate({"weaviate_api_key": "  sekret  "})
		auth.assert_called_once_with("sekret")
		self.assertEqual(kw["auth_credentials"], "AUTH")

	def test_weaviate_blank_api_key_sends_no_credentials(self):
		_r, kw, auth = self._weaviate({"weaviate_api_key": "   "})
		self.assertNotIn("auth_credentials", kw)
		auth.assert_not_called()

	def test_chroma_uses_host_port_and_ssl(self):
		client = MagicMock()
		with patch("chromadb.HttpClient", return_value=client) as http:
			self.assertEqual(connection._readonly_probe("chroma", {"host": "h", "port": 9001, "ssl": True}), (True, "Healthy"))
		self.assertEqual(http.call_args.kwargs, {"host": "h", "port": 9001, "ssl": True})
		with patch("chromadb.HttpClient", return_value=client) as http:
			connection._readonly_probe("chroma", {"host": "h", "port": 9001})
		self.assertFalse(http.call_args.kwargs["ssl"])

	def test_pinecone_requires_a_key_then_lists_indexes_with_it(self):
		with patch("pinecone.Pinecone") as pc:
			with self.assertRaises(frappe.ValidationError):
				connection._readonly_probe("pinecone", {"pinecone_api_key": "   "})
			pc.assert_not_called()
			self.assertEqual(connection._readonly_probe("pinecone", {"pinecone_api_key": " key "}), (True, "Healthy"))
		pc.assert_called_once_with(api_key="key")
		pc.return_value.list_indexes.assert_called_once()

	def test_types_without_a_readonly_probe_return_none(self):
		self.assertIsNone(connection._readonly_probe("pgvector", {}))
		self.assertIsNone(connection._readonly_probe("redis", {}))


class TestConnectionMessages(unittest.TestCase):
	PRIVATE = {"knowledge_type": "pgvector", "pgvector_host": "10.0.0.5"}  # noqa: RUF012

	def _call(self, roles=None, get_roles_error=None, values=None):
		patches = [
			patch.object(connection.frappe, "has_permission", return_value=True),
			patch.object(connection.frappe, "conf", {}, create=True),
			patch("huf.ai.outbound.ssrf.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("10.0.0.5", 0))]),
			patch.object(connection, "get_backend"),
		]
		if get_roles_error:
			patches.append(patch.object(connection.frappe, "get_roles", side_effect=get_roles_error))
		else:
			patches.append(patch.object(connection.frappe, "get_roles", return_value=list(roles or [])))
		for p in patches:
			p.start()
			self.addCleanup(p.stop)
		return connection.test_connection(values or self.PRIVATE)["message"]

	def test_no_session_stays_generic(self):
		self.assertEqual(self._call(get_roles_error=RuntimeError("no session")), connection.BLOCKED)

	def _message(self, site, roles=("System Manager",)):
		with patch.object(connection.frappe, "get_roles", return_value=list(roles)), patch.object(
			frappe.local, "site", site
		):
			return connection._blocked_message()

	def test_admin_message_names_the_site(self):
		msg = self._message("my.site.test")
		self.assertIn("bench --site my.site.test set-config", msg)
		self.assertIn("huf_knowledge_allowed_hosts", msg.split("site config key", 1)[1].split(":", 1)[0])

	def test_admin_message_without_a_site_uses_a_placeholder(self):
		self.assertIn("bench --site <site> set-config", self._message(None))

	def test_other_backends_still_use_the_generic_probe(self):
		with patch.object(connection.frappe, "has_permission", return_value=True), patch.object(
			connection.frappe, "get_roles", return_value=[]
		), patch.object(connection.frappe, "conf", {"huf_knowledge_allowed_hosts": ["10.0.0.5"]}, create=True), patch.object(
			connection, "get_backend"
		) as gb:
			gb.return_value.return_value.health_check.return_value = (True, "")
			out = connection.test_connection(self.PRIVATE)
		self.assertTrue(out["ok"], out)
		gb.assert_called_once_with("pgvector")
		gb.return_value.return_value.initialize.assert_called_once()


class TestOpenBackend(unittest.TestCase):
	def test_uses_the_sources_own_type_and_full_config(self):
		backend = MagicMock()
		get_backend = MagicMock(return_value=lambda: backend)
		with patch("huf.ai.knowledge.backends.get_backend", get_backend), patch(
			"huf.ai.knowledge.indexer._build_backend_config", return_value={"host": "h"}
		):
			got = open_backend(SimpleNamespace(name="KS-1", knowledge_type="chroma"))
		get_backend.assert_called_once_with("chroma")
		backend.initialize.assert_called_once_with("KS-1", {"host": "h"})
		self.assertIs(got, backend)


class TestWeaviateSizes(scope._ScopeCase):
	"""Real batch / page / overfetch sizes (the lane tests read them from the module under test)."""

	tokenization = "word"

	def test_scope_props_are_exactly_site_source_input(self):
		self.assertEqual(wb.SCOPE_PROPS, ("site_name", "knowledge_source", "input_id"))

	def test_delete_batches_hold_one_hundred_ids(self):
		for i in range(250):
			self.collection.add(f"x{i:05d}", scope.A, "BIG")
		self.assertEqual(self.backend(scope.A).delete_chunks("BIG"), 250)
		self.assertEqual([len(b) for b in self.collection.deleted_with], [100, 100, 50])

	def test_pages_hold_five_hundred_objects(self):
		for i in range(503):
			self.collection.add(f"x{i:05d}", scope.A, "BIG")
		calls = []
		original = self.collection.query.fetch_objects

		def spy(**kwargs):
			calls.append(kwargs["limit"])
			return original(**kwargs)

		self.collection.query.fetch_objects = spy
		self.assertEqual(len(self.backend(scope.A)._scoped_ids("BIG")), 503)
		self.assertEqual(calls, [500, 500])

	def test_scoped_fetch_asks_only_for_scope_properties(self):
		seen = []
		original = self.collection.query.fetch_objects

		def spy(**kwargs):
			seen.append(kwargs.get("return_properties"))
			return original(**kwargs)

		self.collection.query.fetch_objects = spy
		self.backend(scope.A)._scoped_ids()
		self.assertEqual(seen, [["site_name", "knowledge_source", "input_id"]])

	def test_legacy_collections_overfetch_four_times_top_k(self):
		backend = self.backend(scope.A)
		with patch.object(backend, "_search_raw", return_value=[]) as raw:
			backend.search("q", top_k=3)
		self.assertEqual(raw.call_args.args[1], 12)

	def test_is_own_rejects_other_sites_and_other_inputs(self):
		backend = self.backend(scope.A)
		own = {"site_name": scope.SITE, "knowledge_source": scope.A, "input_id": "IN1"}
		self.assertTrue(backend._is_own(own))
		self.assertTrue(backend._is_own(own, "IN1"))
		self.assertFalse(backend._is_own({**own, "site_name": "other_site"}))
		self.assertFalse(backend._is_own({**own, "knowledge_source": scope.B}))
		self.assertFalse(backend._is_own(own, "IN2"))

	def test_exact_scope_needs_every_scope_property_to_be_field_tokenized(self):
		for odd in wb.SCOPE_PROPS:
			backend = self.backend(scope.A)
			for p in self.collection.config.get().properties:
				p.tokenization = "word" if p.name == odd else "field"
			self.assertFalse(backend._is_exact_scope(), odd)

	def test_unreadable_collection_config_is_treated_as_not_exact(self):
		backend = self.backend(scope.A)
		self.collection.config = SimpleNamespace(get=MagicMock(side_effect=RuntimeError("no config")))
		self.assertFalse(backend._is_exact_scope())

	def test_vector_store_creation_ensures_the_exact_collection(self):
		backend = wb.WeaviateBackend()
		with patch.object(wb.WeaviateBackend, "_ensure_exact_collection") as ensure, patch.object(
			wb.WeaviateBackend, "_create_weaviate_client", return_value=MagicMock()
		), patch.object(wb, "WeaviateVectorStore", MagicMock(), create=True):
			backend._create_vector_store()
		ensure.assert_called_once()


class TestWeaviateNewCollection(unittest.TestCase):
	def _backend(self):
		client = MagicMock()
		client.collections.exists.return_value = False
		backend = wb.WeaviateBackend()
		backend.client, backend.index_name = client, "Huf_new"
		return backend, client

	def test_schema_has_the_node_schema_and_all_three_scope_properties(self):
		from llama_index.vector_stores.weaviate.utils import NODE_SCHEMA

		backend, client = self._backend()
		with patch.object(frappe, "logger", MagicMock()):
			backend._ensure_exact_collection()
		props = client.collections.create_from_dict.call_args.args[0]["properties"]
		names = [p["name"] for p in props]
		for node in NODE_SCHEMA:
			self.assertIn(node["name"], names)
		for name in ("site_name", "knowledge_source", "input_id"):
			self.assertIn(name, names)
		extra = {p["name"]: p["tokenization"] for p in props if p["name"] in ("site_name", "knowledge_source", "input_id")}
		self.assertEqual(set(extra.values()), {"field"})

	def test_creation_failure_is_logged_and_never_raised(self):
		backend, client = self._backend()
		client.collections.create_from_dict.side_effect = RuntimeError("schema rejected")
		logger = MagicMock()
		with patch.object(frappe, "logger", return_value=logger):
			backend._ensure_exact_collection()
		logger.warning.assert_called_once()


class _FailureCase(sf._SearchCase):
	def _record(self, source="S1"):
		return search_health.record_failure(source)


class TestSearchHealthReasons(unittest.TestCase):
	HINTS = (
		"connect", "refused", "unreachable", "timed out", "timeout", "name or service", "network",
		"max retries", "unavailable", "grpc", "ssl", "reset by peer",
	)

	def test_each_connection_wording_is_unreachable(self):
		class Boom(Exception):  # name contains none of the hints
			pass

		for hint in self.HINTS:
			self.assertEqual(search_health.reason_for(Boom(f"x {hint} y")), search_health.UNREACHABLE, hint)

	def test_exception_type_name_counts(self):
		class ConnectionFailure(Exception):
			pass

		self.assertEqual(search_health.reason_for(ConnectionFailure("x")), search_health.UNREACHABLE)

	def test_plain_texts(self):
		self.assertEqual(search_health.UNREACHABLE, "the search server could not be reached")
		self.assertEqual(search_health.FAILED, "something went wrong")


class TestSearchHealthCounting(_FailureCase):
	def test_counter_is_per_source(self):
		self._record("A")
		self._record("A")
		self._record("B")
		self.db.set_value.assert_not_called()

	def test_flip_marks_error_with_message_commits_clears_and_returns_true(self):
		self.assertFalse(self._record())
		self.assertFalse(self._record())
		self.assertTrue(self._record())
		args = self.db.set_value.call_args.args
		self.assertEqual(args[2]["status"], "Error")
		self.assertIn("Search is not working", args[2]["error_message"])
		self.db.commit.assert_called_once()
		self.assertNotIn(search_health._key("S1"), self.cache.store)
		self._record()  # the counter restarted: one failure is not a second flip
		self.assertEqual(self.db.set_value.call_count, 1)

	def test_window_is_ten_minutes(self):
		with patch.object(search_health.time, "time", return_value=1000.0):
			self._record()
			self._record()
		with patch.object(search_health.time, "time", return_value=1000.0 + 599):
			self._record()
		self.assertEqual(self.db.set_value.call_count, 1)
		self.cache.store.clear()
		self.db.set_value.reset_mock()
		with patch.object(search_health.time, "time", return_value=2000.0):
			self._record()
			self._record()
		with patch.object(search_health.time, "time", return_value=2000.0 + 700):
			self._record()
		self.db.set_value.assert_not_called()

	def test_record_success_never_raises(self):
		self.cache.delete_value = MagicMock(side_effect=RuntimeError("cache down"))
		search_health.record_success("S1")


class TestRetrieverFailureHandling(sf._SearchCase):
	def test_failure_is_logged_with_the_source_name(self):
		with patch.object(retriever.frappe, "log_error") as log:
			self.search()
		self.assertTrue(any("S1" in str(c.kwargs.get("message", "")) for c in log.call_args_list))

	def test_broken_health_bookkeeping_never_breaks_the_search(self):
		with patch.object(retriever.frappe, "log_error") as log, patch.object(
			search_health, "record_failure", side_effect=RuntimeError("cache down")
		):
			out = self.search()
		self.assertEqual(out["errors"], [{"source": "S1", "reason": search_health.UNREACHABLE}])
		self.assertEqual(log.call_count, 2)


class TestTestSearchWithPartialErrors(sf._SearchCase):
	def _call(self, detailed, results=({"text": "hit", "source": "S1"},)):
		outcome = {"results": list(results), "excluded": [], "errors": [{"source": "S2", "reason": "the search failed"}]}
		with patch.object(ks.frappe, "has_permission", return_value=True), patch.object(
			ks.frappe, "get_all", return_value=[]
		), patch("huf.ai.knowledge.insights.playground.playground_search", return_value=outcome), patch.object(
			ks, "_add_input_info", side_effect=lambda rows, _s: rows
		):
			return ks.test_search("S1", "q", detailed=detailed)

	def test_results_with_a_failed_sibling_source_are_returned_not_raised(self):
		self.assertEqual(self._call(0), [{"text": "hit", "source": "S1"}])

	def test_detailed_mode_returns_the_errors_instead_of_raising(self):
		self.assertEqual(self._call(1)["errors"], [{"source": "S2", "reason": "the search failed"}])
		self.assertEqual(self._call(1, results=())["errors"], [{"source": "S2", "reason": "the search failed"}])
