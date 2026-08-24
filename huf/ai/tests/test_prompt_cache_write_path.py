# Copyright (c) 2026, Tridz Technologies Pvt Ltd
# For license information, please see license.txt

"""
Regression tests for the prompt-caching message-assembly write path in
huf/ai/providers/litellm.py: _build_text_content, _format_conversation_history,
_resolve_cache_config, _build_cached_messages.

Headline regression covered here: Bedrock previously got NO cache_control
marker at all, because the old capability check gated on
`provider_name == "anthropic"` literally, rather than on the LiteLLM-prefix
CacheStyle classification now owned by huf.ai.prompt_cache_policy. See
test_bedrock_gets_cache_control_marker_like_anthropic_the_headline_regression
below.
"""

import sys
import os
import inspect
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _stub_env  # noqa: E402

_stub_env.install()

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))

import litellm  # noqa: E402 -- stubbed by _stub_env

from huf.ai.prompt_cache_policy import _reset_pricing_index_for_testing  # noqa: E402
from huf.ai.providers.litellm import (  # noqa: E402
    _build_text_content,
    _format_conversation_history,
    _resolve_cache_config,
    _build_cached_messages,
    run,
    run_stream,
)


def _set_model_cost(model_cost: dict) -> None:
    litellm.model_cost = model_cost
    _reset_pricing_index_for_testing()


class _AgentDoc(dict):
    """Minimal Frappe-Document-like stand-in: supports `.get(key, default)`."""

    def get(self, key, default=None):
        return dict.get(self, key, default)


def _caching_agent_doc(**overrides):
    doc = _AgentDoc(
        enable_prompt_caching=1,
        cache_control_type="ephemeral",
        cache_system_message=1,
        cache_conversation_history=1,
    )
    doc.update(overrides)
    return doc


def _make_agent(instructions="You are a helpful assistant."):
    return SimpleNamespace(instructions=instructions, tools=[])


class TestBuildTextContent(unittest.TestCase):
    def test_caching_disabled_returns_plain_string(self):
        result = _build_text_content("hello", "anthropic", cache_enabled=False, cache_control_type="ephemeral")
        self.assertEqual(result, "hello")

    def test_anthropic_with_caching_enabled_carries_cache_control(self):
        result = _build_text_content("hello", "anthropic", cache_enabled=True, cache_control_type="ephemeral")
        self.assertEqual(result, [{"type": "text", "text": "hello", "cache_control": {"type": "ephemeral"}}])

    def test_bedrock_with_caching_enabled_also_carries_cache_control(self):
        """Headline regression: Bedrock previously got no marker at all under
        the old `provider_name == "anthropic"` gate. It must be treated the
        same as anthropic since both are EXPLICIT-style via LiteLLM
        translation (see prompt_cache_policy module docstring)."""
        result = _build_text_content(
            "hello", "bedrock", cache_enabled=True, cache_control_type="ephemeral"
        )
        self.assertEqual(result, [{"type": "text", "text": "hello", "cache_control": {"type": "ephemeral"}}])

    def test_automatic_provider_with_caching_enabled_wraps_without_cache_control(self):
        for provider in ("openai", "azure", "deepseek", "gemini"):
            result = _build_text_content("hello", provider, cache_enabled=True, cache_control_type="ephemeral")
            self.assertEqual(result, [{"type": "text", "text": "hello"}], msg=f"provider={provider}")
            self.assertNotIn("cache_control", result[0])


class TestFormatConversationHistory(unittest.TestCase):
    def test_empty_history_returns_empty_list(self):
        self.assertEqual(_format_conversation_history([], "anthropic", True, "ephemeral"), [])

    def test_caching_disabled_returns_history_unmarked(self):
        history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}]
        result = _format_conversation_history(history, "anthropic", False, "ephemeral")
        self.assertEqual(result, history)
        self.assertNotIn("cache_control", result[-1]["content"] if isinstance(result[-1]["content"], dict) else "")

    def test_last_message_string_content_gets_cache_control_for_explicit_provider(self):
        history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello there"}]
        result = _format_conversation_history(history, "bedrock", True, "ephemeral")
        self.assertEqual(
            result[-1]["content"],
            [{"type": "text", "text": "hello there", "cache_control": {"type": "ephemeral"}}],
        )
        # Earlier messages are untouched.
        self.assertEqual(result[0]["content"], "hi")

    def test_last_message_string_content_no_cache_control_for_automatic_provider(self):
        history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello there"}]
        result = _format_conversation_history(history, "openai", True, "ephemeral")
        self.assertEqual(result[-1]["content"], [{"type": "text", "text": "hello there"}])

    def test_last_message_list_content_gets_cache_control_on_last_block_only(self):
        history = [
            {
                "role": "assistant",
                "content": [{"type": "text", "text": "part one"}, {"type": "text", "text": "part two"}],
            }
        ]
        result = _format_conversation_history(history, "anthropic", True, "ephemeral")
        blocks = result[-1]["content"]
        self.assertEqual(blocks[0], {"type": "text", "text": "part one"})
        self.assertEqual(blocks[1], {"type": "text", "text": "part two", "cache_control": {"type": "ephemeral"}})


class TestResolveCacheConfig(unittest.TestCase):
    def setUp(self):
        _set_model_cost({"claude-3-5-sonnet-20241022": {"cache_read_input_token_cost": 0.0003}})

    def tearDown(self):
        _reset_pricing_index_for_testing()

    def test_is_local_llm_forces_caching_off_even_with_every_flag_on(self):
        agent_doc = _caching_agent_doc()
        cfg = _resolve_cache_config(
            agent_doc,
            context={},
            is_local_llm=True,
            enhanced_prompt="hi",
            model="claude-3-5-sonnet-20241022",
            provider="Anthropic",
            normalized_model="anthropic/claude-3-5-sonnet-20241022",
        )
        self.assertFalse(cfg["enable_prompt_caching"])

    def test_cache_control_type_auto_never_survives_for_explicit_provider(self):
        agent_doc = _caching_agent_doc(cache_control_type="auto")
        cfg = _resolve_cache_config(
            agent_doc,
            context={},
            is_local_llm=False,
            enhanced_prompt="hi",
            model="claude-3-5-sonnet-20241022",
            provider="Anthropic",
            normalized_model="anthropic/claude-3-5-sonnet-20241022",
        )
        self.assertEqual(cfg["cache_control_type"], "ephemeral")
        self.assertNotEqual(cfg["cache_control_type"], "auto")

    def test_cache_skipped_unsupported_model_true_when_requested_but_unsupported(self):
        _set_model_cost({})  # no pricing at all -> unsupported
        agent_doc = _caching_agent_doc()
        cfg = _resolve_cache_config(
            agent_doc,
            context={},
            is_local_llm=False,
            enhanced_prompt="hi",
            model="claude-3-5-sonnet-20241022",
            provider="Anthropic",
            normalized_model="anthropic/claude-3-5-sonnet-20241022",
        )
        self.assertTrue(cfg["cache_skipped_unsupported_model"])
        self.assertFalse(cfg["model_supports_caching"])

    def test_cache_skipped_unsupported_model_false_when_supported(self):
        agent_doc = _caching_agent_doc()
        cfg = _resolve_cache_config(
            agent_doc,
            context={},
            is_local_llm=False,
            enhanced_prompt="hi",
            model="claude-3-5-sonnet-20241022",
            provider="Anthropic",
            normalized_model="anthropic/claude-3-5-sonnet-20241022",
        )
        self.assertFalse(cfg["cache_skipped_unsupported_model"])
        self.assertTrue(cfg["model_supports_caching"])

    def test_cache_skipped_unsupported_model_false_when_caching_not_requested(self):
        agent_doc = _caching_agent_doc(enable_prompt_caching=0)
        cfg = _resolve_cache_config(
            agent_doc,
            context={},
            is_local_llm=False,
            enhanced_prompt="hi",
            model="claude-3-5-sonnet-20241022",
            provider="Anthropic",
            normalized_model="anthropic/claude-3-5-sonnet-20241022",
        )
        self.assertFalse(cfg["cache_skipped_unsupported_model"])


class TestBuildCachedMessages(unittest.TestCase):
    def setUp(self):
        _set_model_cost({
            "claude-3-5-sonnet-20241022": {"cache_read_input_token_cost": 0.0003},
            "anthropic.claude-3-5-sonnet-20241022-v2:0": {"cache_read_input_token_cost": 0.0003},
        })

    def tearDown(self):
        _reset_pricing_index_for_testing()

    def _cfg(self, model, normalized_model, provider="Anthropic", **overrides):
        agent_doc = _caching_agent_doc(**overrides)
        return _resolve_cache_config(
            agent_doc,
            context={},
            is_local_llm=False,
            enhanced_prompt="what is the weather?",
            model=model,
            provider=provider,
            normalized_model=normalized_model,
        )

    def _serialize(self, messages):
        """Flatten messages into something a plain 'cache_control' in x check can run against."""
        return messages

    def _contains_cache_control(self, messages) -> bool:
        for msg in messages:
            content = msg.get("content")
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and "cache_control" in block:
                        return True
            elif isinstance(content, dict) and "cache_control" in content:
                return True
        return False

    def test_anthropic_caching_enabled_system_message_carries_cache_control(self):
        cfg = self._cfg("claude-3-5-sonnet-20241022", "anthropic/claude-3-5-sonnet-20241022")
        agent = _make_agent()
        messages = _build_cached_messages(agent, cfg, context={}, provider_name="anthropic")

        system_msgs = [m for m in messages if m["role"] == "system"]
        self.assertEqual(len(system_msgs), 1)
        self.assertEqual(
            system_msgs[0]["content"],
            [{"type": "text", "text": agent.instructions, "cache_control": {"type": "ephemeral"}}],
        )

    def test_bedrock_caching_enabled_system_message_also_carries_cache_control(self):
        """Regression test for the headline bug: Bedrock previously received
        no cache_control anywhere in the assembled messages."""
        cfg = self._cfg(
            "anthropic.claude-3-5-sonnet-20241022-v2:0",
            "bedrock/anthropic.claude-3-5-sonnet-20241022-v2:0",
            provider="Bedrock",
        )
        agent = _make_agent()
        messages = _build_cached_messages(agent, cfg, context={}, provider_name="bedrock")

        self.assertTrue(self._contains_cache_control(messages))
        system_msgs = [m for m in messages if m["role"] == "system"]
        self.assertEqual(
            system_msgs[0]["content"],
            [{"type": "text", "text": agent.instructions, "cache_control": {"type": "ephemeral"}}],
        )

    def test_automatic_providers_never_emit_cache_control_anywhere(self):
        for provider_prefix, model in (
            ("openai", "gpt-4o"),
            ("deepseek", "deepseek-chat"),
            ("gemini", "gemini-1.5-pro"),
        ):
            _set_model_cost({model: {"cache_read_input_token_cost": 0.0001}})
            cfg = self._cfg(model, f"{provider_prefix}/{model}", provider=provider_prefix)
            agent = _make_agent()
            context = {
                "conversation_history": [{"role": "user", "content": "earlier turn"}],
                "files": [],
            }
            messages = _build_cached_messages(agent, cfg, context=context, provider_name=provider_prefix)
            self.assertFalse(
                self._contains_cache_control(messages),
                msg=f"provider_prefix={provider_prefix} produced a cache_control block",
            )

    def test_caching_disabled_content_is_plain_string_not_list(self):
        cfg = self._cfg("claude-3-5-sonnet-20241022", "anthropic/claude-3-5-sonnet-20241022", enable_prompt_caching=0)
        agent = _make_agent()
        messages = _build_cached_messages(agent, cfg, context={}, provider_name="anthropic")

        system_msgs = [m for m in messages if m["role"] == "system"]
        self.assertEqual(system_msgs[0]["content"], agent.instructions)
        self.assertIsInstance(system_msgs[0]["content"], str)

    def test_cache_control_type_auto_request_never_survives_into_emitted_marker(self):
        cfg = self._cfg(
            "claude-3-5-sonnet-20241022", "anthropic/claude-3-5-sonnet-20241022", cache_control_type="auto"
        )
        agent = _make_agent()
        messages = _build_cached_messages(agent, cfg, context={}, provider_name="anthropic")

        system_msgs = [m for m in messages if m["role"] == "system"]
        cache_control = system_msgs[0]["content"][0]["cache_control"]
        self.assertEqual(cache_control["type"], "ephemeral")
        self.assertNotEqual(cache_control["type"], "auto")


class TestStreamingNonStreamingParity(unittest.TestCase):
    """Documents (rather than fully proves) that run() and run_stream() share
    the same cache-assembly helpers instead of each carrying its own inline
    copy -- the kind of drift that produced the original three-copies-of-the-
    same-logic bug this module was built to eliminate.

    What this DOES prove: both `run` and `run_stream` call the exact same
    module-level `_resolve_cache_config` and `_build_cached_messages`
    functions (verified both by identity -- there is only one function object
    per name at module scope, not a per-path redefinition -- and by source
    inspection confirming each function's body calls out to those helpers by
    name rather than reimplementing message assembly inline).

    What this does NOT prove: that `run` and `run_stream` pass equivalent
    arguments to those helpers, or produce byte-identical `messages` lists
    for the same inputs end-to-end. That would require actually invoking
    both async functions against a live (or much more fully mocked) LiteLLM
    call, including network/streaming behaviour, which is out of scope for
    a standalone unit test with no bench and no live provider.
    """

    def test_run_and_run_stream_reference_the_same_helper_function_objects(self):
        import huf.ai.providers.litellm as litellm_module

        self.assertIs(litellm_module._resolve_cache_config, _resolve_cache_config)
        self.assertIs(litellm_module._build_cached_messages, _build_cached_messages)
        # There is exactly one `_resolve_cache_config` / `_build_cached_messages`
        # symbol in the module -- not a run-local and a run_stream-local copy.
        self.assertEqual(litellm_module.run.__globals__["_resolve_cache_config"], _resolve_cache_config)
        self.assertEqual(litellm_module.run_stream.__globals__["_resolve_cache_config"], _resolve_cache_config)

    def test_run_source_calls_shared_helpers_by_name(self):
        source = inspect.getsource(run)
        self.assertIn("_resolve_cache_config(", source)
        self.assertIn("_build_cached_messages(", source)

    def test_run_stream_source_calls_shared_helpers_by_name(self):
        source = inspect.getsource(run_stream)
        self.assertIn("_resolve_cache_config(", source)
        self.assertIn("_build_cached_messages(", source)


if __name__ == "__main__":
    unittest.main()
