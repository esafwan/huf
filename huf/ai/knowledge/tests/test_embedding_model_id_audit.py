"""Mutation-audit backfill for the embedding model id (Track-Item: AUDIT-MUT-1).

Covers branches of ``effective_embedding_model`` and ``get_embedding_options`` that the
lane tests left unpinned: the picker must offer the same LiteLLM id that indexing resolves.
"""

import unittest
from typing import ClassVar
from unittest.mock import MagicMock, patch

from huf.ai.knowledge.embedding import resolve_embedding_config
from huf.ai.knowledge.ingestion.embedding_model_id import (
	EmbeddingModelError,
	effective_embedding_model,
)


class TestEffectiveEmbeddingModel(unittest.TestCase):
	def test_openrouter_prefix_is_not_doubled(self):
		self.assertEqual(
			effective_embedding_model("openrouter/openai/text-embedding-3-small", "Router", "openrouter"),
			"openrouter/openai/text-embedding-3-small",
		)

	def test_brand_routes_for_jina_together_azure(self):
		self.assertEqual(effective_embedding_model("jina-embeddings-v3", "J", "jina"), "jina_ai/jina-embeddings-v3")
		self.assertEqual(effective_embedding_model("bge-large", "T", "together"), "together_ai/bge-large")
		self.assertEqual(effective_embedding_model("ada-002", "A", "azure"), "azure/ada-002")

	def test_prefixed_id_is_kept_for_brand_routed_providers(self):
		self.assertEqual(effective_embedding_model("voyage/voyage-3", "V", "voyage"), "voyage/voyage-3")
		self.assertEqual(effective_embedding_model("jina_ai/x", "J", "jina"), "jina_ai/x")

	def test_no_provider_information_leaves_model_untouched(self):
		self.assertEqual(effective_embedding_model("nomic-embed-text", None, None), "nomic-embed-text")
		self.assertIsNone(effective_embedding_model(None, "P", "openai"))

	def test_provider_name_only_still_routes(self):
		self.assertEqual(effective_embedding_model("text-embedding-3-small", "OpenAI", None), "openai/text-embedding-3-small")


class TestResolveFallsBackToSourceProvider(unittest.TestCase):
	def test_provider_without_name_or_brand_uses_source_embedding_provider(self):
		prov = MagicMock()
		prov.get.side_effect = lambda k, d=None: {"provider_name": None, "provider_brand": None}.get(k, d)
		prov.is_local_llm = 0
		prov.get_password.return_value = "secret"
		src = MagicMock()
		src.embedding_model = "text-embedding-3-small"
		src.vector_dimension = 8
		src.embedding_provider = "OpenAI"
		docs = {"Knowledge Source": src, "AI Provider": prov}
		with patch("frappe.get_doc", side_effect=lambda dt, *_a, **_k: docs[dt]), patch("frappe.conf", {}):
			self.assertEqual(resolve_embedding_config("S")["model"], "openai/text-embedding-3-small")


class TestEmbeddingOptionsModelId(unittest.TestCase):
	PROVIDERS: ClassVar[list[dict]] = [
		{"name": "G", "provider_name": "Google", "provider_brand": "google", "is_local_llm": 0},
		{"name": "A", "provider_name": "Anthropic", "provider_brand": "anthropic", "is_local_llm": 0},
	]
	MODELS: ClassVar[list[dict]] = [
		{"model_name": "claude-x", "provider": "A"},
		{"model_name": "gemini-embedding-001", "provider": "G"},
	]

	def _options(self):
		from huf.ai.knowledge.api import embedding_models as mod

		calls = []

		def get_list(doctype, **kw):
			calls.append((doctype, kw))
			return [dict(p) for p in self.PROVIDERS] if doctype == "AI Provider" else [dict(m) for m in self.MODELS]

		with patch.object(mod.frappe, "has_permission", return_value=True), patch.object(
			mod.frappe, "get_list", side_effect=get_list
		), patch.object(mod, "get_decrypted_password", return_value="key"):
			return mod.get_embedding_options(), calls

	def test_brand_is_requested_and_model_id_is_the_litellm_id(self):
		res, calls = self._options()
		self.assertIn("provider_brand", calls[0][1]["fields"])
		google = [m for m in res["models"] if m["provider"] == "G"]
		self.assertEqual([m["model_id"] for m in google], ["gemini/gemini-embedding-001"])

	def test_providers_without_embeddings_are_never_offered(self):
		res, _calls = self._options()
		self.assertEqual([m["model_name"] for m in res["models"]], ["gemini-embedding-001"])
		self.assertTrue(all("model_id" in m for m in res["models"]))

	def test_error_class_is_a_value_error(self):
		self.assertTrue(issubclass(EmbeddingModelError, ValueError))
