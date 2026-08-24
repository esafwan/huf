# Copyright (c) 2026, Tridz Technologies Pvt Ltd
# For license information, please see license.txt

"""
Regression tests for huf.ai.prompt_cache_policy -- the single owner of "how
does prompt caching work for this provider?" (see the module docstring for
the EXPLICIT / AUTOMATIC / UNSUPPORTED taxonomy this replaces three drifted
copies of).

Covers:
  - resolve_style: prefix -> CacheStyle table, including the deliberate
    vertex_ai -> UNSUPPORTED carve-out.
  - normalize_cache_control_type: "auto"/junk always collapses to
    "ephemeral" for EXPLICIT providers; AUTOMATIC/UNSUPPORTED never emit a
    marker at all.
  - supports_caching: requires BOTH a non-UNSUPPORTED style AND cache
    pricing metadata -- the invariant that makes "provider claims caching
    support but the write path never implemented it" structurally
    impossible.
  - CachePolicy.breakpoints: [] for non-EXPLICIT styles even with every
    agent flag on (this was an observability bug that got fixed).
  - MAX_CHECKPOINTS == 4.
  - context_segments.compute_prefix_breakpoints: now a thin wrapper over
    resolve_policy(...).breakpoints(...); output must be unchanged for an
    EXPLICIT case and [] for an AUTOMATIC case.
"""

import sys
import os
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _stub_env  # noqa: E402

_stub_env.install()

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))

import litellm  # noqa: E402 -- stubbed by _stub_env, patched per-test below

from huf.ai.prompt_cache_policy import (  # noqa: E402
    CacheStyle,
    CachePolicy,
    resolve_style,
    normalize_cache_control_type,
    supports_caching,
    model_has_cache_pricing,
    resolve_policy,
    _reset_pricing_index_for_testing,
)
from huf.ai.context_segments import compute_prefix_breakpoints  # noqa: E402


def _set_model_cost(model_cost: dict) -> None:
    """Point the stubbed litellm.model_cost at a fresh table and clear the
    lazily-built pricing index + lru_cache so the new table takes effect."""
    litellm.model_cost = model_cost
    _reset_pricing_index_for_testing()


class TestResolveStyle(unittest.TestCase):
    def test_anthropic_is_explicit(self):
        self.assertEqual(resolve_style("anthropic"), CacheStyle.EXPLICIT)

    def test_bedrock_is_explicit(self):
        self.assertEqual(resolve_style("bedrock"), CacheStyle.EXPLICIT)

    def test_openai_is_automatic(self):
        self.assertEqual(resolve_style("openai"), CacheStyle.AUTOMATIC)

    def test_azure_is_automatic(self):
        self.assertEqual(resolve_style("azure"), CacheStyle.AUTOMATIC)

    def test_deepseek_is_automatic(self):
        self.assertEqual(resolve_style("deepseek"), CacheStyle.AUTOMATIC)

    def test_gemini_is_automatic(self):
        self.assertEqual(resolve_style("gemini"), CacheStyle.AUTOMATIC)

    def test_vertex_ai_is_unsupported(self):
        # Deliberate, NOT an oversight: LiteLLM has open defects on this path
        # (BerriAI/litellm#14293 cache-enabled Vertex requests always fail on
        # an invalid cache header, #20418 misplaced cache_control, #23149
        # unstripped `scope` field), and LiteLLM's own docs exclude
        # vertex_ai/ from automatic cache-control injection. Emitting markers
        # here would turn today's silent no-op into hard request failures.
        # Do NOT "fix" this to EXPLICIT without those upstream issues closing.
        self.assertEqual(resolve_style("vertex_ai"), CacheStyle.UNSUPPORTED)

    def test_unknown_prefix_is_unsupported(self):
        self.assertEqual(resolve_style("some_unknown_provider"), CacheStyle.UNSUPPORTED)

    def test_empty_or_none_is_unsupported(self):
        self.assertEqual(resolve_style(""), CacheStyle.UNSUPPORTED)
        self.assertEqual(resolve_style(None), CacheStyle.UNSUPPORTED)

    def test_lookup_is_case_insensitive(self):
        self.assertEqual(resolve_style("Anthropic"), CacheStyle.EXPLICIT)
        self.assertEqual(resolve_style("BEDROCK"), CacheStyle.EXPLICIT)
        self.assertEqual(resolve_style("OpenAI"), CacheStyle.AUTOMATIC)

    def test_lookup_strips_whitespace(self):
        self.assertEqual(resolve_style("  anthropic  "), CacheStyle.EXPLICIT)
        self.assertEqual(resolve_style("\tbedrock\n"), CacheStyle.EXPLICIT)


class TestNormalizeCacheControlType(unittest.TestCase):
    def test_explicit_style_normalizes_auto_and_junk_to_ephemeral(self):
        for requested in ("auto", "", None, "garbage-value", "AUTO"):
            self.assertEqual(
                normalize_cache_control_type(CacheStyle.EXPLICIT, requested),
                "ephemeral",
                msg=f"requested={requested!r}",
            )

    def test_explicit_style_ephemeral_stays_ephemeral(self):
        self.assertEqual(normalize_cache_control_type(CacheStyle.EXPLICIT, "ephemeral"), "ephemeral")

    def test_automatic_style_always_returns_none(self):
        for requested in ("auto", "ephemeral", "", None, "junk"):
            self.assertIsNone(normalize_cache_control_type(CacheStyle.AUTOMATIC, requested))

    def test_unsupported_style_always_returns_none(self):
        for requested in ("auto", "ephemeral", "", None, "junk"):
            self.assertIsNone(normalize_cache_control_type(CacheStyle.UNSUPPORTED, requested))


class TestSupportsCaching(unittest.TestCase):
    def tearDown(self):
        _reset_pricing_index_for_testing()

    def test_requires_both_style_and_pricing__pricing_without_supported_style_is_false(self):
        # Model HAS cache pricing, but the provider prefix is UNSUPPORTED
        # (e.g. vertex_ai). This must be False -- pricing metadata alone
        # must never imply the write path can actually cache.
        _set_model_cost({"gemini-pro": {"cache_read_input_token_cost": 0.001}})
        self.assertFalse(supports_caching("gemini-pro", "vertex_ai"))

    def test_requires_both_style_and_pricing__supported_style_without_pricing_is_false(self):
        # Provider style is EXPLICIT (anthropic), but the model has no cache
        # pricing entry at all. Must be False.
        _set_model_cost({"claude-3-5-sonnet-20241022": {"cache_read_input_token_cost": None}})
        self.assertFalse(supports_caching("claude-3-5-sonnet-20241022", "anthropic"))

    def test_both_style_and_pricing_present_is_true(self):
        # This invariant -- BOTH conditions required -- is what makes the old
        # Bedrock bug (provider "supported" in one place, unimplemented in
        # another) structurally impossible: a provider only reports
        # supported once resolve_style AND model_has_cache_pricing agree.
        _set_model_cost({"anthropic.claude-3-5-sonnet-20241022-v2:0": {"cache_read_input_token_cost": 0.0003}})
        self.assertTrue(supports_caching("anthropic.claude-3-5-sonnet-20241022-v2:0", "bedrock"))

    def test_neither_style_nor_pricing_is_false(self):
        _set_model_cost({})
        self.assertFalse(supports_caching("some-model", "some_unknown_provider"))


class TestModelHasCachePricing(unittest.TestCase):
    def tearDown(self):
        _reset_pricing_index_for_testing()

    def test_empty_model_name_is_false(self):
        self.assertFalse(model_has_cache_pricing(""))
        self.assertFalse(model_has_cache_pricing(None))

    def test_strips_prefix_before_lookup(self):
        _set_model_cost({"anthropic.claude-3-opus-20240229": {"cache_read_input_token_cost": 0.0015}})
        self.assertTrue(model_has_cache_pricing("bedrock/anthropic.claude-3-opus-20240229"))


class TestCachePolicyMaxCheckpoints(unittest.TestCase):
    def test_max_checkpoints_is_four(self):
        self.assertEqual(CachePolicy.MAX_CHECKPOINTS, 4)


class TestCachePolicyBreakpoints(unittest.TestCase):
    def _policy(self, style, enabled=True, cache_system_message=True, cache_conversation_history=True):
        return CachePolicy(
            style=style,
            enabled=enabled,
            cache_system_message=cache_system_message,
            cache_conversation_history=cache_conversation_history,
        )

    def test_automatic_style_returns_empty_even_with_every_flag_on(self):
        # Regression test for the observability bug: the original
        # compute_prefix_breakpoints reported a phantom breakpoint purely
        # off the agent flags, even for providers (e.g. OpenAI) that never
        # receive a cache_control marker at all. Fixed by gating on style.
        policy = self._policy(CacheStyle.AUTOMATIC)
        result = policy.breakpoints("system instructions", [{"role": "user", "content": "hi"}])
        self.assertEqual(result, [])

    def test_unsupported_style_returns_empty_even_with_every_flag_on(self):
        policy = self._policy(CacheStyle.UNSUPPORTED)
        result = policy.breakpoints("system instructions", [{"role": "user", "content": "hi"}])
        self.assertEqual(result, [])

    def test_explicit_style_returns_instructions_and_history_with_16_char_hex_hash(self):
        policy = self._policy(CacheStyle.EXPLICIT)
        history = [{"role": "user", "content": "hello there"}]
        result = policy.breakpoints("system instructions", history)

        markers = {entry["marker"]: entry["prefix_hash"] for entry in result}
        self.assertEqual(set(markers), {"instructions", "history"})
        for prefix_hash in markers.values():
            self.assertEqual(len(prefix_hash), 16)
            int(prefix_hash, 16)  # raises ValueError if not valid hex

    def test_explicit_style_disabled_policy_returns_empty(self):
        policy = self._policy(CacheStyle.EXPLICIT, enabled=False)
        result = policy.breakpoints("system instructions", [{"role": "user", "content": "hi"}])
        self.assertEqual(result, [])

    def test_explicit_style_respects_individual_flags(self):
        policy = self._policy(CacheStyle.EXPLICIT, cache_system_message=False, cache_conversation_history=True)
        history = [{"role": "user", "content": "hello there"}]
        result = policy.breakpoints("system instructions", history)
        markers = {entry["marker"] for entry in result}
        self.assertEqual(markers, {"history"})


class TestResolvePolicy(unittest.TestCase):
    """Light integration coverage over resolve_policy, wiring the pieces above together."""

    def tearDown(self):
        _reset_pricing_index_for_testing()

    def test_is_local_llm_forces_enabled_false_even_if_agent_wants_caching(self):
        _set_model_cost({"claude-3-5-sonnet-20241022": {"cache_read_input_token_cost": 0.0003}})
        agent_doc = {
            "enable_prompt_caching": 1,
            "cache_control_type": "ephemeral",
            "cache_system_message": 1,
            "cache_conversation_history": 1,
        }
        policy = resolve_policy("claude-3-5-sonnet-20241022", "anthropic", agent_doc, is_local_llm=True)
        self.assertFalse(policy.enabled)

    def test_agent_wants_caching_but_model_unsupported_disables_policy(self):
        _set_model_cost({})
        agent_doc = {"enable_prompt_caching": 1}
        policy = resolve_policy("some-model", "openai", agent_doc, is_local_llm=False)
        self.assertFalse(policy.enabled)


class TestComputePrefixBreakpoints(unittest.TestCase):
    """compute_prefix_breakpoints is now a thin wrapper over
    resolve_policy(...).breakpoints(...) -- these pin its output shape."""

    def tearDown(self):
        _reset_pricing_index_for_testing()

    def test_explicit_case_returns_instructions_and_history_breakpoints(self):
        _set_model_cost({"anthropic.claude-3-5-sonnet-20241022-v2:0": {"cache_read_input_token_cost": 0.0003}})
        agent_doc = {
            "enable_prompt_caching": 1,
            "cache_system_message": 1,
            "cache_conversation_history": 1,
        }
        agent = type("Agent", (), {"instructions": "system instructions"})()
        history = [{"role": "user", "content": "hello there"}]

        result = compute_prefix_breakpoints(
            agent_doc, agent, "anthropic.claude-3-5-sonnet-20241022-v2:0", "anthropic", history
        )

        markers = {entry["marker"]: entry["prefix_hash"] for entry in result}
        self.assertEqual(set(markers), {"instructions", "history"})
        for prefix_hash in markers.values():
            self.assertEqual(len(prefix_hash), 16)
            int(prefix_hash, 16)  # raises ValueError if not valid hex

    def test_automatic_case_returns_empty(self):
        _set_model_cost({"gpt-4o": {"cache_read_input_token_cost": 0.00025}})
        agent_doc = {
            "enable_prompt_caching": 1,
            "cache_system_message": 1,
            "cache_conversation_history": 1,
        }
        agent = type("Agent", (), {"instructions": "system instructions"})()
        history = [{"role": "user", "content": "hello there"}]

        result = compute_prefix_breakpoints(agent_doc, agent, "gpt-4o", "openai", history)

        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main()
