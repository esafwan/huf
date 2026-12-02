"""Mutation-audit backfill for error mapping and embedding usage (Track-Item: AUDIT-MUT-1).

Pins every wording the plain-error rules accept, the dimension-mismatch hints, the token/cost
bookkeeping and its wiring into the embedding calls and the indexer.
"""

import unittest
from types import SimpleNamespace
from unittest import mock
from unittest.mock import MagicMock, patch

import frappe

from huf.ai.knowledge import embedding, indexer
from huf.ai.knowledge.ingestion import embedding_usage as eu
from huf.ai.knowledge.ingestion import usage as usage_mod
from huf.ai.knowledge.library.reasons import friendly_reason

MODEL_NOT_FOUND = "That embedding model was not found for this provider."
SIZE_RULE = "The embedding model does not match this source. Switch back to the original model, or rebuild the source in Settings."
SIZE = "The embedding model does not match this source: it gives 3072 values but the source expects 1536. Switch back to the original model, or rebuild the source in Settings."


class TestReasonWordings(unittest.TestCase):
	def test_model_not_found_wording_is_plain_and_fixed(self):
		self.assertEqual(friendly_reason("litellm.NotFoundError: x"), MODEL_NOT_FOUND)

	def test_every_model_not_found_wording(self):
		for raw in (
			"litellm.NotFoundError: nope",
			"404 model_not_found",
			"No such model: foo",
			"models/foo is not found",
			"model foo does not exist",
			"model foo is not available",
			"x not found for API version v1",
		):
			self.assertEqual(friendly_reason(raw), MODEL_NOT_FOUND, raw)
			self.assertEqual(friendly_reason(raw, source=True), MODEL_NOT_FOUND, raw)

	def test_model_not_found_wins_over_not_supported(self):
		raw = "model foo not found, or is not supported for embedContent"
		self.assertEqual(friendly_reason(raw), MODEL_NOT_FOUND)

	def test_api_key_wordings(self):
		for raw in ("API key not valid. Please pass a valid key.", "error: API_KEY_INVALID"):
			self.assertEqual(friendly_reason(raw), "The API key was rejected. Check it in the AI provider settings.", raw)

	def test_rate_limit_wordings(self):
		for raw in ("RESOURCE_EXHAUSTED", "resource exhausted", "You exceeded your current quota"):
			self.assertIn("limiting requests", friendly_reason(raw), raw)

	def test_dimension_wordings(self):
		for raw in ("vector size mismatch", "index expects 1536 dimensions", "AssertionError", "wrong dimension"):
			self.assertEqual(friendly_reason(raw), SIZE_RULE, raw)


class TestStoredErrorHints(unittest.TestCase):
	def setUp(self):
		frappe.local.huf_embed_dim = 3072
		self.addCleanup(setattr, frappe.local, "huf_embed_dim", None)

	def test_each_dimension_hint_rewrites_the_message(self):
		for text in (
			"wrong dimension",
			"it expects 1536",
			"bad vector size",
			"bad shape (1, 3072)",
			"size mismatch",
			"AssertionError raised in add",
		):
			self.assertEqual(eu.stored_error(ValueError(text), 1536), SIZE, text)

	def test_unknown_expected_or_actual_dimension_keeps_the_text(self):
		self.assertEqual(eu.stored_error(AssertionError("boom"), None), "boom")
		self.assertEqual(eu.stored_error(AssertionError("boom"), 0), "boom")
		frappe.local.huf_embed_dim = None
		self.assertEqual(eu.stored_error(AssertionError("boom"), 1536), "boom")

	def test_long_text_is_cut_and_empty_text_names_the_class(self):
		self.assertEqual(len(eu.stored_error(RuntimeError("x" * 900), 1536)), 500)
		self.assertEqual(eu.stored_error(RuntimeError(), 1536), "RuntimeError")


class TestRecordResponse(unittest.TestCase):
	def setUp(self):
		eu.pop_usage()
		frappe.local.huf_embed_dim = None
		self.addCleanup(eu.pop_usage)

	def _resp(self, total=None, prompt=None, data=None):
		return SimpleNamespace(
			data=[{"embedding": [0.0] * 4}] if data is None else data,
			usage=SimpleNamespace(total_tokens=total, prompt_tokens=prompt),
		)

	def test_prompt_tokens_are_used_when_total_is_missing(self):
		with patch("litellm.cost_per_token", return_value=(0.0, 0.0)):
			eu.record_response(self._resp(total=None, prompt=7), "m")
		self.assertEqual(eu.pop_usage()["tokens"], 7)

	def test_total_tokens_win_over_prompt_tokens(self):
		with patch("litellm.cost_per_token", return_value=(0.0, 0.0)):
			eu.record_response(self._resp(total=10, prompt=3), "m")
		self.assertEqual(eu.pop_usage()["tokens"], 10)

	def test_zero_tokens_record_nothing_and_never_price(self):
		with patch("litellm.cost_per_token") as price:
			eu.record_response(self._resp(total=0, prompt=0), "m")
		price.assert_not_called()
		self.assertEqual(eu.pop_usage(), {"tokens": 0, "cost": 0.0})

	def test_cost_is_prompt_plus_completion_price_for_prompt_tokens_only(self):
		with patch("litellm.cost_per_token", return_value=(0.001, 0.002)) as price:
			eu.record_response(self._resp(total=100), "gemini/x")
		self.assertAlmostEqual(eu.pop_usage()["cost"], 0.003)
		self.assertEqual(price.call_args.kwargs, {"model": "gemini/x", "prompt_tokens": 100, "completion_tokens": 0})

	def test_usage_persists_between_calls(self):
		with patch("litellm.cost_per_token", return_value=(0.5, 0.0)):
			eu.record_response(self._resp(total=1), "m")
		self.assertEqual(eu.pop_usage(), {"tokens": 1, "cost": 0.5})

	def test_first_call_in_a_fresh_request_is_not_lost(self):
		if hasattr(frappe.local, "huf_embed_usage"):
			del frappe.local.huf_embed_usage
		with patch("litellm.cost_per_token", return_value=(0.0, 0.0)):
			eu.record_response(self._resp(total=9), "m")
		self.assertEqual(eu.pop_usage()["tokens"], 9)

	def test_malformed_response_never_raises(self):
		eu.record_response(self._resp(total=5, data=[{}]), "m")
		eu.record_response(SimpleNamespace(), "m")

	def test_dimension_is_the_vector_length(self):
		eu.record_response(self._resp(total=1), "m")
		self.assertEqual(eu.last_dimension(), 4)


class TestRecordEmbeddingUsage(unittest.TestCase):
	def test_default_usage_is_whatever_was_accumulated(self):
		eu.pop_usage()
		self.addCleanup(eu.pop_usage)
		eu.record_response(
			SimpleNamespace(data=[], usage=SimpleNamespace(total_tokens=33, prompt_tokens=33)), "m"
		)
		sql = MagicMock()
		with patch.object(usage_mod.frappe, "db", SimpleNamespace(sql=sql)), patch("litellm.cost_per_token", return_value=(0.0, 0.0)):
			usage_mod.record_embedding_usage("KS-1")
		self.assertEqual(sql.call_args[0][1][0], 33)

	def test_sql_adds_to_the_running_totals(self):
		sql = MagicMock()
		with patch.object(usage_mod.frappe, "db", SimpleNamespace(sql=sql)):
			usage_mod.record_embedding_usage("KS-1", {"tokens": 10, "cost": 0.5})
		text = " ".join(sql.call_args[0][0].split())
		self.assertIn("embedding_tokens = IFNULL(embedding_tokens, 0) + %s", text)
		self.assertIn("embedding_cost = IFNULL(embedding_cost, 0) + %s", text)
		self.assertIn("WHERE name = %s", text)


class TestEmbeddingCallsRecordUsage(unittest.TestCase):
	def setUp(self):
		eu.pop_usage()
		self.addCleanup(eu.pop_usage)

	def _response(self, n, tokens):
		return SimpleNamespace(
			data=[{"index": i, "embedding": [0.1, 0.2]} for i in range(n)],
			usage=SimpleNamespace(total_tokens=tokens, prompt_tokens=tokens),
		)

	def test_get_embedding_records_tokens(self):
		with patch("frappe.conf", {}), patch("litellm.embedding", return_value=self._response(1, 12)), patch(
			"litellm.cost_per_token", return_value=(0.0, 0.0)
		):
			embedding.get_embedding("hi", "openai/x")
		self.assertEqual(eu.pop_usage()["tokens"], 12)

	def test_get_embeddings_records_tokens_of_every_batch(self):
		with patch("frappe.conf", {}), patch("litellm.embedding", return_value=self._response(1, 5)), patch(
			"litellm.cost_per_token", return_value=(0.0, 0.0)
		):
			embedding.get_embeddings(["a", "b", "c"], "openai/x", batch_size=1)
		self.assertEqual(eu.pop_usage()["tokens"], 15)


class TestIndexerUsageWiring(unittest.TestCase):
	def _run(self, add_chunks):
		doc = MagicMock()
		doc.name, doc.knowledge_source, doc.input_type = "KI-1", "KS-1", "URL"
		doc.get.return_value = None
		source = MagicMock()
		source.name, source.status, source.chunk_size, source.chunk_overlap = "KS-1", "Ready", 512, 50
		source.knowledge_type, source.vector_dimension = "sqlite_fts", 1536
		docs = {"Knowledge Input": doc, "Knowledge Source": source}
		extracted = SimpleNamespace(text="hello there", title="t", metadata={}, character_count=11)
		chunk = SimpleNamespace(chunk_index=0, text="hello there", char_start=0, char_end=11)
		backend = MagicMock()
		backend.add_chunks.side_effect = add_chunks
		with patch("frappe.get_doc", side_effect=lambda dt, *_a, **_k: docs[dt]), patch.object(
			indexer.frappe, "db", MagicMock()
		), patch("frappe.log_error"), patch.object(indexer, "_extract_text", return_value=extracted), patch.object(
			indexer, "chunk_text", return_value=[chunk]
		), patch.object(indexer, "get_backend", return_value=lambda: backend), patch.object(
			indexer, "_build_backend_config", return_value={}
		), patch.object(indexer, "update_source_stats"), patch(
			"huf.ai.knowledge.hooks.recompute_source_status"
		), patch.object(indexer, "record_embedding_usage") as record, patch.object(indexer, "now_datetime"):
			result = indexer.process_knowledge_input("KI-1", skip_lock=True)
		return result, doc, source, record

	def _embed(self, tokens):
		def add_chunks(_chunks):
			with patch("litellm.cost_per_token", return_value=(0.0, 0.0)):
				eu.record_response(
					SimpleNamespace(
						data=[{"embedding": [0.0] * 4}], usage=SimpleNamespace(total_tokens=tokens, prompt_tokens=tokens)
					),
					"m",
				)
			return 1

		return add_chunks

	def test_only_this_inputs_embeddings_are_billed_to_the_source(self):
		eu.pop_usage()
		self.addCleanup(eu.pop_usage)
		eu.record_response(  # stale usage left by an earlier, unrelated embedding call
			SimpleNamespace(data=[], usage=SimpleNamespace(total_tokens=999, prompt_tokens=999)), "m"
		)
		result, _doc, _source, record = self._run(self._embed(120))
		self.assertEqual(result["status"], "success")
		record.assert_called_once()
		self.assertEqual(record.call_args[0][0], "KS-1")
		self.assertEqual(record.call_args[0][1]["tokens"], 120)

	def test_dimension_mismatch_is_stored_as_the_plain_sentence(self):
		frappe.local.huf_embed_dim = 3072
		self.addCleanup(setattr, frappe.local, "huf_embed_dim", None)

		def boom(_chunks):
			raise AssertionError()

		result, doc, source, record = self._run(boom)
		self.assertEqual(result["status"], "error")
		self.assertEqual(doc.error_message, SIZE)
		self.assertEqual(source.error_message, SIZE)
		record.assert_not_called()
