"""
Embedding Infrastructure for Knowledge System.

Provides model-agnostic embedding functions using LiteLLM's unified API.
Supports OpenAI, Gemini, Cohere, HuggingFace, and any LiteLLM-compatible provider.
"""

from typing import Any

import frappe



class EmbeddingDimensionError(ValueError):
	"""The model returned vectors of a different size than the source is configured for."""


def check_dimension(vectors: list[list[float]], expected: int | None) -> None:
	"""Raise one plain, backend-independent error when a vector has the wrong size."""
	if not expected or not vectors:
		return
	actual = len(vectors[0])
	if actual != int(expected):
		raise EmbeddingDimensionError(
			f"The embedding size ({actual}) does not match this source ({int(expected)}). "
			"Change the dimension in Settings and rebuild."
		)


def _record_usage(response: Any, model: str) -> None:
	"""Accumulate embedding tokens (and list-price cost when known) for the current job."""
	try:
		usage = getattr(response, "usage", None)
		tokens = int(getattr(usage, "total_tokens", 0) or getattr(usage, "prompt_tokens", 0) or 0)
		if not tokens:
			return
		cost = 0.0
		try:
			import litellm

			prompt_cost, completion_cost = litellm.cost_per_token(
				model=model, prompt_tokens=tokens, completion_tokens=0
			)
			cost = float(prompt_cost or 0) + float(completion_cost or 0)
		except Exception:
			pass  # no price data for this model: tokens are still useful
		acc = getattr(frappe.local, "huf_embed_usage", None) or {"tokens": 0, "cost": 0.0}
		acc["tokens"] += tokens
		acc["cost"] += cost
		frappe.local.huf_embed_usage = acc
	except Exception:
		pass


def pop_usage() -> dict[str, float]:
	"""Return and reset the usage accumulated since the last call."""
	acc = getattr(frappe.local, "huf_embed_usage", None) or {"tokens": 0, "cost": 0.0}
	frappe.local.huf_embed_usage = {"tokens": 0, "cost": 0.0}
	return acc


# Maximum texts per batch request (most APIs cap at 2048, we use conservative default)
DEFAULT_BATCH_SIZE = 100


def get_embedding(
	text: str,
	model: str,
	api_key: str | None = None,
	api_base: str | None = None,
	expected_dimension: int | None = None,
) -> list[float]:
	"""
	Get embedding vector for a single text string.

	Timeout is configurable via site_config key litellm_embedding_timeout (default: 600s).

	Args:
		text: The text to embed.
		model: LiteLLM model identifier (e.g. 'openai/text-embedding-3-small').
		api_key: Optional API key. If None, resolved from environment or provider config.
		api_base: Optional API base URL for custom endpoints.

	Returns:
		List of floats representing the embedding vector.
	"""
	import litellm

	timeout = frappe.conf.get("litellm_embedding_timeout") or 600

	kwargs = {"model": model, "input": [text]}
	if api_key:
		kwargs["api_key"] = api_key
	if api_base:
		kwargs["api_base"] = api_base

	kwargs["request_timeout"] = timeout

	response = litellm.embedding(**kwargs)
	_record_usage(response, model)
	vector = response.data[0]["embedding"]
	check_dimension([vector], expected_dimension)
	return vector


def get_embeddings(
	texts: list[str],
	model: str,
	api_key: str | None = None,
	api_base: str | None = None,
	batch_size: int = DEFAULT_BATCH_SIZE,
	expected_dimension: int | None = None,
) -> list[list[float]]:
	"""
	Get embedding vectors for multiple texts with batched requests.

	Processes texts in batches to respect API rate limits and payload size constraints.
	Ollama models use batch_size=1 to avoid runner stability issues with batched embed.

	Timeout is configurable via site_config key litellm_embedding_timeout (default: 600s).
	Increase this on slower machines or when using local models like Ollama.

	Args:
		texts: List of texts to embed.
		model: LiteLLM model identifier.
		api_key: Optional API key.
		api_base: Optional API base URL.
		expected_dimension: When set, a vector of another size raises EmbeddingDimensionError.
		batch_size: Number of texts per API call. Default: 100.

	Returns:
		List of embedding vectors, one per input text (preserves order).
	"""
	import litellm

	if not texts:
		return []

	# Ollama embedding runner can hang on batched requests; force single-item batches
	if model.startswith("ollama/"):
		batch_size = 1

	all_embeddings = []
	timeout = frappe.conf.get("litellm_embedding_timeout") or 600

	for i in range(0, len(texts), batch_size):
		batch = texts[i : i + batch_size]

		kwargs = {"model": model, "input": batch}
		if api_key:
			kwargs["api_key"] = api_key
		if api_base:
			kwargs["api_base"] = api_base

		kwargs["request_timeout"] = timeout

		try:
			response = litellm.embedding(**kwargs)
		except Exception as e:
			msg = str(e)
			if "400" in msg and model.startswith("ollama/"):
				frappe.logger("huf").warning(
					"Ollama /api/embed returned 400, retrying with batch_size=1 and /api/embeddings fallback"
				)
				response = litellm.embedding(**kwargs)
			else:
				raise

		_record_usage(response, model)
		# Sort by index to guarantee order matches input
		sorted_data = sorted(response.data, key=lambda x: x["index"])
		batch_embeddings = [item["embedding"] for item in sorted_data]
		check_dimension(batch_embeddings, expected_dimension)
		all_embeddings.extend(batch_embeddings)

	return all_embeddings


def resolve_embedding_config(knowledge_source: str) -> dict[str, Any]:
	"""
	Resolve embedding configuration from a Knowledge Source document.

	Reads the embedding_model, vector_dimension, and embedding_provider fields
	from the Knowledge Source DocType and resolves the API key from the linked
	AI Provider.

	Args:
		knowledge_source: Name of the Knowledge Source document.

	Returns:
		Dict with keys: model, dimension, api_key, api_base
	"""
	source = frappe.get_doc("Knowledge Source", knowledge_source)

	model = source.embedding_model
	dimension = source.vector_dimension or 1536

	api_key = None
	api_base = None

	if source.embedding_provider:
		provider = frappe.get_doc("AI Provider", source.embedding_provider)
		api_key = provider.get_password("api_key") if provider.api_key else None
		# The AI Provider field is ``api_base_url`` (there is no ``api_base`` field); same precedence as chat:
		# api_base_url first, then url+port for local providers. Without this, embeddings for a provider that
		# only sets api_base_url went to the hosted default endpoint, with the provider's key.
		from huf.ai.providers.litellm import _resolve_api_base

		api_base = _resolve_api_base(provider)

		# Bare names ('gemini-embedding-001') would be routed by LiteLLM to the wrong backend
		# (Vertex AI); derive the id from the provider brand exactly like chat does.
		from huf.ai.knowledge.embedding_model_id import effective_embedding_model

		model = effective_embedding_model(
			model, provider.get("provider_name") or source.embedding_provider, provider.get("provider_brand")
		)

	# Fallback to site_config for Ollama
	if not api_base:
		api_base = frappe.conf.get("ollama_api_base") or None

	return {
		"model": model,
		"dimension": dimension,
		"api_key": api_key,
		"api_base": api_base,
	}
