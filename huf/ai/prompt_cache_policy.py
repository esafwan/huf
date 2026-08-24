# Copyright (c) 2026, Tridz Technologies Pvt Ltd
# For license information, please see license.txt

"""
Prompt Cache Policy
====================
Single owner of "how does prompt caching work for this provider?".

Before this module the answer was re-derived independently in
``huf/ai/providers/litellm.py`` (cache_control marker construction),
``huf/ai/context_segments.py`` (breakpoint fingerprinting for observability),
and the pricing heuristic in ``huf/ai/prompt_cache_capabilities.py`` — each
reading a slightly different signal, which is how a provider can end up
"supported" in one place and unimplemented in another.

There are exactly three ways a provider's caching can behave, and every
provider must be classified as one of them:

  - ``EXPLICIT``: the caller must mark which prefix to cache by attaching a
    ``cache_control`` block to specific content parts. Anthropic works this
    way natively. Bedrock ALSO works this way from our side: LiteLLM's
    ``BedrockConverseConfig.transform_request`` translates the very same
    ``cache_control: {"type": "ephemeral"}`` marker into Bedrock's native
    ``cachePoint`` block, so we never hand-roll ``cachePoint`` ourselves —
    we just emit the Anthropic-shaped marker and let LiteLLM translate it.
    Anthropic-on-Vertex is the same model family via a different transport
    and is EXPLICIT for the same reason.
  - ``AUTOMATIC``: the provider caches server-side on its own heuristics
    (e.g. OpenAI, Azure OpenAI, DeepSeek, Gemini) and expects no marker at
    all. Sending a ``cache_control`` block here is either ignored or
    rejected depending on provider — so callers must send nothing.
  - ``UNSUPPORTED``: caching cannot engage for this provider at all today.

The table below is keyed on the **LiteLLM prefix** — the first path segment
of the already-normalized model string (e.g. ``"bedrock"`` out of
``"bedrock/anthropic.claude-3-5-sonnet..."``), NOT the Frappe Provider
doctype's brand/name field. Keying on the Frappe provider name was the
actual bug: a Frappe provider named e.g. "AWS Bedrock" or "Bedrock Prod"
never matched a hardcoded string comparison against "bedrock", silently
falling through to unsupported/automatic behaviour. The LiteLLM prefix is
the thing that actually determines request shape, so it is the only key
this module trusts.
"""

from __future__ import annotations

import functools
import hashlib
from dataclasses import dataclass, field
from enum import Enum


class CacheStyle(str, Enum):
    """How a provider engages prompt caching, keyed by LiteLLM prefix."""

    EXPLICIT = "explicit"  # we must send cache_control markers
    AUTOMATIC = "automatic"  # provider caches server-side; send nothing
    UNSUPPORTED = "unsupported"  # caching cannot engage


# LiteLLM prefix -> CacheStyle. Keyed on the first path segment of the
# normalized model string (see module docstring). Unknown prefixes fall
# through to UNSUPPORTED via resolve_style()'s default.
_PROVIDER_STYLE: dict[str, CacheStyle] = {
    "anthropic": CacheStyle.EXPLICIT,
    "bedrock": CacheStyle.EXPLICIT,
    # Anthropic-on-Vertex is deliberately NOT marked EXPLICIT. LiteLLM has open
    # defects on this path (BerriAI/litellm#14293 cache-enabled Vertex requests
    # always fail on an invalid cache header, #20418 misplaced cache_control,
    # #23149 unstripped `scope` field), and LiteLLM's own docs exclude
    # vertex_ai/ from automatic cache-control injection. Emitting markers here
    # would turn today's silent no-op into hard request failures, so Vertex
    # reports as UNSUPPORTED (via the default) until those close.
    "openai": CacheStyle.AUTOMATIC,
    "azure": CacheStyle.AUTOMATIC,
    "deepseek": CacheStyle.AUTOMATIC,
    "gemini": CacheStyle.AUTOMATIC,
}

# Only "ephemeral" is a valid cache_control type for EXPLICIT providers
# (Anthropic and Bedrock-via-LiteLLM-translation both only accept it).
_EXPLICIT_CACHE_CONTROL_TYPE = "ephemeral"


def resolve_style(provider_prefix: str) -> CacheStyle:
    """Return the :class:`CacheStyle` for a LiteLLM model prefix.

    ``provider_prefix`` should be the first path segment of the normalized
    model string (e.g. ``"bedrock"`` from ``"bedrock/anthropic.claude-..."``),
    not a Frappe Provider doctype name. Unknown/blank prefixes are
    UNSUPPORTED.
    """
    if not provider_prefix:
        return CacheStyle.UNSUPPORTED
    return _PROVIDER_STYLE.get(provider_prefix.strip().lower(), CacheStyle.UNSUPPORTED)


# ---------------------------------------------------------------------------
# Pricing-metadata index (absorbs huf/ai/prompt_cache_capabilities.py)
# ---------------------------------------------------------------------------

# Boundary character classes reused per lookup key; matches the semantics of
# the original prompt_cache_capabilities.model_supports_prompt_caching:
# "(^|[/\-.:@])<target>([/\-:@]|$)" against each lowercased litellm.model_cost
# key, target being the model name with any "prefix/" stripped.
#
# NOTE the asymmetry, which is load-bearing: the LEADING class includes "."
# but the TRAILING class does not. A target immediately followed by "." in
# the db key (e.g. target "anthropic" against db key
# "anthropic.claude-3-opus-20240229") must NOT match, because "." is not a
# valid trailing boundary in the original regex.
_LEADING_BOUNDARY_CHARS = "/-.:@"
_TRAILING_BOUNDARY_CHARS = "/-:@"

_pricing_index: dict[str, bool] | None = None


def _build_pricing_index() -> dict[str, bool]:
    """Build the model-substring -> has-cache-pricing index once, lazily.

    For every key in ``litellm.model_cost`` we enumerate every substring
    that the original boundary regex could match against that key (see
    module-level boundary-char comment for the leading/trailing asymmetry)
    and record it as having cache pricing if that entry's
    ``cache_read_input_token_cost`` is not None. A later lookup for a given
    target model name is then a dict hit instead of an O(n) regex scan of
    the whole pricing table, while remaining behaviour-identical to the
    original regex (including the asymmetric boundary classes).

    Returns {} (and leaves the module able to retry later) if the litellm
    import fails.
    """
    try:
        import litellm
    except ImportError:
        return {}

    index: dict[str, bool] = {}

    for db_key, entry in litellm.model_cost.items():
        has_cache_pricing = bool(entry.get("cache_read_input_token_cost") is not None)
        key = db_key.lower()
        n = len(key)

        # Valid start offsets: position 0, or right after any leading-
        # boundary character (this mirrors "(^|[/\-.:@])" in the regex).
        starts = [0] + [i + 1 for i, ch in enumerate(key) if ch in _LEADING_BOUNDARY_CHARS]

        # Valid end offsets: the end of the key, or right before any
        # trailing-boundary character (this mirrors "([/\-:@]|$)").
        ends = [n] + [i for i, ch in enumerate(key) if ch in _TRAILING_BOUNDARY_CHARS]

        for s in starts:
            for e in ends:
                if e <= s:
                    continue
                segment = key[s:e]
                index[segment] = index.get(segment, False) or has_cache_pricing

    return index


def _get_pricing_index() -> dict[str, bool]:
    global _pricing_index
    if _pricing_index is None:
        _pricing_index = _build_pricing_index()
    return _pricing_index


def _reset_pricing_index_for_testing() -> None:
    """Clear the lazy index and the ``model_has_cache_pricing`` lru_cache.

    The index is a module-global sentinel and ``model_has_cache_pricing`` is
    ``lru_cache``d, so once either has been populated in a process, swapping
    ``litellm.model_cost`` (e.g. between test cases) will not be reflected
    without this. Not used by production code paths.
    """
    global _pricing_index
    _pricing_index = None
    model_has_cache_pricing.cache_clear()


@functools.lru_cache(maxsize=512)
def model_has_cache_pricing(model_name: str) -> bool:
    """Return True if *model_name* has cache-read pricing in LiteLLM's model_cost.

    Absorbs the logic from the now-superseded
    ``huf.ai.prompt_cache_capabilities.model_supports_prompt_caching``, but
    backed by a module-level index built once on first use instead of a
    linear regex scan of ``litellm.model_cost`` (thousands of entries) on
    every call. Returns False if litellm is unavailable, same as before.

    The index (see ``_build_pricing_index``) enumerates every substring of
    every db key that the original boundary regex could match, so a lookup
    here is provably equivalent to running that regex against the whole
    table — no regex fallback is needed.
    """
    if not model_name:
        return False

    index = _get_pricing_index()
    if not index:
        return False

    target = model_name.split("/", 1)[-1].lower() if "/" in model_name else model_name.lower()

    return index.get(target, False)


def supports_caching(model_name: str, provider_prefix: str) -> bool:
    """True only if the provider's style engages caching AND the model has cache pricing.

    Both conditions are required. This is what makes "provider claimed as
    supporting caching but the write path never implemented it" structurally
    impossible: a provider prefix missing from the style table, or a model
    with no cache pricing metadata, both correctly report unsupported.
    """
    return resolve_style(provider_prefix) is not CacheStyle.UNSUPPORTED and model_has_cache_pricing(model_name)


def normalize_cache_control_type(style: CacheStyle, requested: str | None) -> str | None:
    """Normalize a requested cache_control type against the provider's style.

    EXPLICIT providers (Anthropic, Bedrock-via-translation, Vertex Anthropic)
    accept only "ephemeral" — anything else, including "auto", empty string,
    or None, normalizes to "ephemeral". AUTOMATIC/UNSUPPORTED providers never
    emit a marker, so this returns None for them regardless of ``requested``.
    """
    if style is CacheStyle.EXPLICIT:
        if requested and requested.strip():
            # Only "ephemeral" is a valid value for EXPLICIT providers today;
            # any other requested value is coerced to it rather than passed
            # through, since neither Anthropic nor Bedrock-via-LiteLLM accept
            # anything else.
            return _EXPLICIT_CACHE_CONTROL_TYPE
        return _EXPLICIT_CACHE_CONTROL_TYPE
    return None


def _hash_prefix(text: str | None) -> str | None:
    if not text:
        return None
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()[:16]


@dataclass
class CachePolicy:
    """Resolved caching behaviour for one model/provider/agent combination.

    Built by :func:`resolve_policy`; callers should treat this as read-only.
    """

    style: CacheStyle
    enabled: bool
    cache_control_type: str | None
    cache_system_message: bool
    cache_conversation_history: bool
    supported: bool
    skipped_unsupported_model: bool

    MAX_CHECKPOINTS = 4  # Bedrock allows at most 4 cache checkpoints per request.

    _checkpoint_count: int = field(default=0, init=False, repr=False)

    def decorate(self, text: str, *, marker: bool):
        """Build provider-compatible message content, mirroring `_build_text_content`.

        Returns the plain ``text`` string unless the policy is enabled and
        ``marker`` is True. When those hold:

          - EXPLICIT style: returns
            ``[{"type": "text", "text": text, "cache_control": {"type": self.cache_control_type}}]``.
          - AUTOMATIC style: returns ``[{"type": "text", "text": text}]`` — a
            list with NO cache_control block. This mirrors today's
            ``_build_text_content`` behaviour exactly: when
            ``cache_enabled`` is True but the provider isn't Anthropic, it
            still wraps content in the list shape (some providers expect
            content parts, not a bare string, once multi-part formatting is
            in play) but omits the marker, since AUTOMATIC providers accept
            no such marker at all.
          - UNSUPPORTED: never enabled, so this branch is unreachable in
            practice, but returns the plain string for safety.
        """
        if not marker or not self.enabled:
            return text

        if self.style is CacheStyle.EXPLICIT:
            self._register_checkpoint()
            return [{"type": "text", "text": text, "cache_control": {"type": self.cache_control_type}}]

        if self.style is CacheStyle.AUTOMATIC:
            return [{"type": "text", "text": text}]

        return text

    def _register_checkpoint(self) -> None:
        self._checkpoint_count += 1
        if self._checkpoint_count > self.MAX_CHECKPOINTS:
            raise ValueError(
                f"prompt_cache_policy: exceeded MAX_CHECKPOINTS ({self.MAX_CHECKPOINTS}); "
                "Bedrock allows at most 4 cache checkpoints per request. A 5th breakpoint "
                "must fail here, in our code, rather than as an opaque provider API error."
            )

    @property
    def checkpoint_count(self) -> int:
        return self._checkpoint_count

    def breakpoints(self, instructions: str | None, history: list | None) -> list[dict]:
        """Fingerprint the cache-control breakpoints this policy would gate.

        Mirrors ``context_segments.compute_prefix_breakpoints``' gating and
        hashing (sha256[:16] of the prefix text), but is ALSO gated on
        ``self.style is CacheStyle.EXPLICIT``. The original function reports
        breakpoints purely off the Agent's cache_system_message /
        cache_conversation_history flags and model-pricing support, so it
        would report a phantom "history" breakpoint for an AUTOMATIC
        provider (e.g. OpenAI) even though no cache_control marker is ever
        sent for that provider. Returning [] for non-EXPLICIT providers here
        is the fix.
        """
        if not self.enabled or self.style is not CacheStyle.EXPLICIT:
            return []

        result: list[dict] = []

        if self.cache_system_message and instructions:
            prefix_hash = _hash_prefix(instructions)
            if prefix_hash:
                result.append({"marker": "instructions", "prefix_hash": prefix_hash})

        if self.cache_conversation_history and history:
            last = history[-1] if history else None
            last_content = last.get("content") if isinstance(last, dict) else None
            prefix_hash = _hash_prefix(last_content if isinstance(last_content, str) else None)
            if prefix_hash:
                result.append({"marker": "history", "prefix_hash": prefix_hash})

        return result


def resolve_policy(
    model_name: str,
    provider_prefix: str,
    agent_doc,
    *,
    is_local_llm: bool = False,
) -> CachePolicy:
    """Resolve the full :class:`CachePolicy` for one run.

    ``agent_doc`` is expected to be a Frappe-doc-like object supporting
    ``.get(key, default)`` (a real Document, a `_dict`, or a plain dict all
    satisfy this) — e.g. the Agent doctype instance, exposing
    ``enable_prompt_caching``, ``cache_control_type``,
    ``cache_system_message``, and ``cache_conversation_history``.

    Local LLM providers (Ollama, LM Studio) never support cache_control
    blocks, so ``is_local_llm=True`` forces ``enabled`` False regardless of
    every other flag — this preserves the existing rule in
    ``providers/litellm.py._resolve_cache_config``.
    """
    style = resolve_style(provider_prefix)

    agent_wants_caching = bool(agent_doc.get("enable_prompt_caching", 0)) if agent_doc else False
    cache_system_message = bool(agent_doc.get("cache_system_message", 0)) if agent_doc else False
    cache_conversation_history = bool(agent_doc.get("cache_conversation_history", 0)) if agent_doc else False
    requested_cache_control_type = agent_doc.get("cache_control_type") if agent_doc else None

    supported = agent_wants_caching and not is_local_llm and supports_caching(model_name, provider_prefix)
    skipped_unsupported_model = bool(agent_wants_caching and not is_local_llm and not supported)

    enabled = supported and not is_local_llm

    cache_control_type = normalize_cache_control_type(style, requested_cache_control_type) if enabled else None

    return CachePolicy(
        style=style,
        enabled=enabled,
        cache_control_type=cache_control_type,
        cache_system_message=cache_system_message,
        cache_conversation_history=cache_conversation_history,
        supported=supported,
        skipped_unsupported_model=skipped_unsupported_model,
    )
