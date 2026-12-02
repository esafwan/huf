"""LiteLLM model id for an embedding model, derived from the AI Provider brand.

A bare name such as ``gemini-embedding-001`` makes LiteLLM guess the route (it picks
Vertex AI, which needs ADC, not the provider key). Chat solves this in
``_normalize_model_name``; embeddings reuse it so both resolve identically.
"""


def effective_embedding_model(model: str | None, provider_name: str | None, brand: str | None) -> str | None:
	"""Return the LiteLLM id. Idempotent: an id that already has a route prefix is kept."""
	if not model or not provider_name and not brand:
		return model
	from huf.ai.providers.litellm import _normalize_model_name

	# OpenRouter and similar gateways take "vendor/model" and need their own prefix on top.
	if "/" in model and (brand or provider_name or "").lower() != "openrouter":
		return model
	effective = _normalize_model_name(model, provider_name or brand or "", brand=brand)
	# Embeddings use the plain ollama route; _normalize_model_name returns the chat route.
	if effective.startswith("ollama_chat/"):
		effective = "ollama/" + effective[len("ollama_chat/") :]
	return effective
