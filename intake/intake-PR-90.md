# Intake Dossier — PR #90: Voice agent abstraction layer

- Source: https://github.com/tridz-dev/huf/pull/90
- Author: esafwan (generated via Cursor background agent; head branch `cursor/voice-agent-abstraction-layer-d80c`)
- State: OPEN, **draft**, single commit `43e645d1` (2025-12-29)
- Base: `develop` · Merge base: `9bf874e` (merge of PR #88, late Dec 2025)
- Size: +1194 / −173 across 9 files
- CI (at PR head): **Frappe Linter — fail**, **Server — fail**, Vulnerable Dependency Check — pass
- GitHub merge status: `CONFLICTING` / `DIRTY`
- Dossier compiled: 2026-07-20, against `origin/develop` @ `95daa90`

---

## 1. Current purpose and implementation

The PR introduces a voice-agent abstraction layer so that voice providers
(ElevenLabs, Gemini, OpenAI) share one interface, analogous to what
`RunProvider`/`huf/ai/run.py` does for text agents.

Structure added under a new package `huf/ai/voice/`:

- `base.py` — `VoiceAgentBase` (ABC): `get_signed_url()`, `handle_webhook()`,
  `validate_webhook_signature()`, `stream_realtime()`, plus shared helpers
  `get_provider_settings()` / `get_agent_config()` that read `AI Provider` and
  `Agent` DocTypes.
- `router.py` — `VoiceAgentRouter`: static dispatch table
  (`elevenlabs` / `gemini` / `google`→gemini / `openai`), module auto-detect
  fallback, and pass-through `get_signed_url()` / `handle_webhook()`.
- `providers/elevenlabs.py` — full port of the existing ConvAI logic: signed
  URL fetch, HMAC-SHA256 webhook signature check, post-call-transcription
  webhook → `Agent Run` + `Agent Message` persistence + call-recording
  download. `stream_realtime()` raises `NotImplementedError`.
- `providers/gemini.py` — real-time WebSocket streaming against a **LiteLLM
  proxy** (`{LITELLM_PROXY_URL}/v1/realtime?model=google/...`), session
  config, base64 audio append, plus a `process_voice_call()` convenience that
  persists transcripts via `ConversationManager`.
- `providers/openai.py` — placeholder: `get_signed_url()` returns a
  `wss://api.openai.com/v1/realtime` descriptor; streaming is
  `NotImplementedError`.
- `README.md` — usage docs.

The existing module `huf/ai/providers/elevenlabs_convai_api.py` is rewritten
into a thin backward-compat shim: same whitelisted endpoints
(`health`, `get_signed_url`, `get_agent_id`, `handle_elevenlabs_webhook`),
but delegating to `VoiceAgentRouter`.

## 2. Relevance

- The concept is aligned with the project's provider-abstraction direction
  (LiteLLM unification, `RunProvider` routing). A voice equivalent is a
  reasonable architectural addition, and no voice abstraction exists on
  `develop` today (`huf/ai/voice/` does not exist there).
- However the *code* is 7 months stale, is a draft with failing CI, contains
  functional bugs (§7), and its rewrite of the ElevenLabs API module predates
  a security hardening that has since landed on `develop` — merging as-is
  would silently revert that hardening.
- Overlap risk: PRs #403/#414 ("canonical audio service") are actively
  reworking adjacent audio/STT/TTS surfaces (`audio_service.py`,
  `audio_api.py`, `transcription_handler.py`, chat/trigger wrappers). Any
  voice-layer revival must be coordinated with that work to avoid two
  competing audio abstractions.

## 3. Diff and affected modules

| File | Change | Notes |
| :--- | :----- | :---- |
| `huf/ai/providers/elevenlabs_convai_api.py` | modified (−143/+37 net) | Rewritten as shim over `VoiceAgentRouter`; drops rate limiting and fail-closed signature check added later on develop |
| `huf/ai/voice/__init__.py` | new (10 LOC) | Exports `VoiceAgentRouter` |
| `huf/ai/voice/base.py` | new (127 LOC) | ABC + DocType config helpers |
| `huf/ai/voice/router.py` | new (143 LOC) | Static provider map + dispatch |
| `huf/ai/voice/providers/__init__.py` | new (3 LOC) | — |
| `huf/ai/voice/providers/elevenlabs.py` | new (315 LOC) | Port of pre-hardening ConvAI logic |
| `huf/ai/voice/providers/gemini.py` | new (311 LOC) | LiteLLM-proxy WebSocket realtime |
| `huf/ai/voice/providers/openai.py` | new (87 LOC) | Placeholder only |
| `huf/ai/voice/README.md` | new (138 LOC) | Docs |

Affected runtime surface: the guest-accessible whitelisted endpoints in
`elevenlabs_convai_api.py`, `Elevenlabs Settings` consumption, and (new)
`LITELLM_PROXY_URL` env/site-config dependency for Gemini. No DocType schema
changes, no hooks changes, no frontend changes.

## 4. Relationship to develop

- Merge base `9bf874e` (Dec 2025); `develop` has advanced **1256 commits**
  since.
- Only one file overlaps with develop's history: `huf/ai/providers/elevenlabs_convai_api.py`.
  Develop commit `14eb42c` (2026-06-17, "fix: Harden ElevenLabs ConvAI API
  and webhook verification") added: `@rate_limit(10/min)` on the guest
  `get_signed_url`/`get_agent_id` endpoints, a fail-closed
  `_verify_webhook_signature` helper, and removal of key/ID length disclosure
  from `health()`. The PR's rewrite is based on the pre-hardening version.
- All `huf/ai/voice/*` paths are new on both sides → conflict-free additions.
- `Agent Run` fields used by the ported code (`start_time`, `call_recording`)
  still exist on develop. `ConversationManager.add_message(...)` signature
  usage matches.
- The PR's `get_signed_url` shim reads `settings.agent` via `hasattr` — no
  such field exists on `Elevenlabs Settings` (`agent_id`, `provider`,
  `webhook_secret` only); it silently falls back to a
  `frappe.db.get_value("Agent", {"provider": ...})` guess.

## 5. Conflicts and overlapping PRs

**Merge conflicts** (verified with `git merge-tree`): exactly one —
`huf/ai/providers/elevenlabs_convai_api.py` (content conflict vs the
14eb42c hardening). Resolution must keep develop's hardening (rate limits,
fail-closed signature verification, non-disclosing health response) and only
re-plumb the delegation.

**Overlapping PRs** (open, checked 2026-07-20):

- #403 / #414 — `refactor(audio): canonical audio service…`: adjacent
  audio-domain refactor (STT/TTS/chat/trigger wrappers, frontend). No shared
  files, but strong conceptual overlap — a voice-provider abstraction and a
  canonical audio service must be designed to compose, not duplicate.
- #91 — "OpenAI tool pattern": same Cursor batch, docs-only, no overlap.
- No other open PR touches `elevenlabs_convai_api.py` or introduces
  `huf/ai/voice/`.

## 6. Remaining work (to make the PR mergeable)

1. Rebase/rewrite onto current develop; resolve the
   `elevenlabs_convai_api.py` conflict preserving the 14eb42c hardening.
2. Fix the webhook routing bug (§7.1) — currently every ElevenLabs webhook
   returns `ignored`.
3. Fix Gemini `stream_realtime()` concurrency — `send_audio()` is never
   scheduled, so no audio is ever sent (§7.2).
4. Declare the `websockets` dependency in `pyproject.toml` and pin to a
   version whose API matches (`additional_headers` vs `extra_headers`) (§7.3).
5. Port develop's security hardening into `voice/providers/elevenlabs.py`
   (fail-closed signature check, rate limiting at the shim endpoints) (§7.4).
6. Decide scope: either implement the OpenAI provider or drop the placeholder
   from this PR.
7. Reconcile with the audio-service refactor (#403/#414) — single source of
   truth for audio/voice concerns.
8. Add tests (§8), mark ready-for-review, get CI green (Linter and Server
   jobs currently fail at the PR head).

## 7. Risks

1. **Webhook logic broken end-to-end.** `VoiceAgentRouter.handle_webhook()`
   unwraps `{type, data}` and passes only `data` to
   `provider.handle_webhook()`, but the ElevenLabs provider requires
   `request_data["type"] == "post_call_transcription"`. Result: all
   production transcription webhooks return `{"status": "ignored"}` and no
   runs/messages are recorded. Silent data loss.
2. **Gemini streaming is a no-op.** Inside `stream_realtime()`,
   `send_audio()` is defined but never awaited or wrapped in
   `asyncio.gather`/`create_task`; only the listen loop runs. The feature was
   never functionally exercised.
3. **Undeclared dependency.** `websockets` is imported but absent from
   `pyproject.toml`; `additional_headers=` only exists in newer websockets
   releases (older API used `extra_headers=`) — version pin required.
4. **Security regression on merge.** The shim drops `@rate_limit` from
   guest endpoints and the ported provider uses the old fail-open signature
   check (verification skipped when the `elevenlabs-signature` header is
   absent). Merging without re-applying 14eb42c re-opens those findings.
5. **Stale draft, bot-generated.** One commit, no human review, failing CI,
   no tests, author activity only via Cursor agent. Confidence in unverified
   external API shapes (LiteLLM proxy `/v1/realtime`, session event names) is
   low — they are assumptions, not validated contracts.
6. **Fragile agent resolution.** `frappe.db.get_value("Agent", {"provider": ...})`
   picks an arbitrary agent when several share a provider; behavior differs
   from the explicit `agent_id` matching used before.
7. **Architectural collision risk** with the in-flight canonical audio
   service (#403/#414).

## 8. Required tests

- Unit: router dispatch for `elevenlabs`/`gemini`/`google`/`openai` +
  unknown-provider error; module auto-detect fallback.
- Unit: ElevenLabs `validate_webhook_signature` — valid, tampered, expired
  timestamp, and **missing-header (must fail closed)** cases.
- Unit/integration: `handle_elevenlabs_webhook` end-to-end with a recorded
  `post_call_transcription` payload → asserts `Agent Run`, ordered
  `Agent Message`s, and `call_recording` are created (mock the audio download).
- Unit: Gemini `get_signed_url` URL/ws-scheme normalization; `stream_realtime`
  with a mocked websocket verifying `session.update` + audio frames are
  actually sent (regression for §7.2).
- Contract check (manual/staging): real ElevenLabs webhook round-trip; real
  Gemini realtime session via LiteLLM proxy, since these API shapes are
  unverified assumptions.
- Regression: existing suite (`bench run-tests --app huf`) plus the two
  failing CI jobs (Frappe Linter, Server) green.

## 9. Recommended disposition

**Do not merge. Close or supersede with a scoped rewrite.**

The abstraction idea is sound and worth keeping as a design reference, but
the PR itself is a 7-month-old, single-commit bot draft with failing CI, a
real conflict, a security regression against develop's hardening, an
end-to-end broken webhook path, and a non-functional Gemini implementation.
Repairing it in place costs roughly the same as rewriting the (small) shim +
provider port on current develop, and a rewrite can be scoped to compose
with the canonical audio service (#403/#414) instead of competing with it.

If the release train wants to salvage rather than close: treat it as a
*repair* task — new branch from develop, cherry-pick only `huf/ai/voice/*`
(new files, conflict-free), drop the `elevenlabs_convai_api.py` rewrite
initially, fix §7.1–§7.4, add §8 tests, and only then re-introduce the shim
with hardening intact.

## 10. Atomic subtasks (difficulty / risk / uncertainty)

| # | Subtask | Difficulty | Risk | Uncertainty |
| :- | :------ | :--------- | :--- | :---------- |
| 1 | Branch from develop; add `huf/ai/voice/` (base, router, providers, README) as-is | S | Low | Low |
| 2 | Fix router↔provider webhook payload contract (pass wrapped `{type, data}` through) | S | Medium (silent webhook loss until fixed) | Low |
| 3 | Port 14eb42c hardening into `voice/providers/elevenlabs.py` (fail-closed signature, missing-header rejection) | S | High (security) | Low |
| 4 | Fix Gemini `stream_realtime` to schedule `send_audio` concurrently (`asyncio.gather`) | M | High (feature is dead code otherwise) | Medium (event schema unverified) |
| 5 | Add `websockets` to `pyproject.toml` with compatible pin; fix header kwarg | S | Medium | Medium |
| 6 | Unit tests: router, signature validation, webhook e2e, gemini stream (mocked ws) | M | Medium | Low |
| 7 | Decide OpenAI provider: implement or remove placeholder | S–M | Low | Medium |
| 8 | Re-introduce `elevenlabs_convai_api.py` shim **with** rate limits + hardening preserved; keep endpoint signatures stable | S | High (guest surface) | Low |
| 9 | Design review vs canonical audio service (#403/#414): define boundary voice vs audio | M | High | High |
| 10 | Staging validation: real ElevenLabs webhook + real Gemini realtime session | M | Medium | High (external APIs) |

## 11. Acceptance criteria (for any salvage/repair of this PR)

- `huf/ai/voice/` present with base/router/providers; `huf` imports cleanly.
- ElevenLabs post-call webhook (signed, valid payload) creates `Agent Run` +
  ordered `Agent Message`s + recording; unsigned/expired/tampered/missing
  signatures are rejected fail-closed; non-transcription types return
  `ignored`.
- Guest endpoints keep `@rate_limit(10/min)` and the non-disclosing `health`
  response from develop.
- Gemini `stream_realtime` demonstrably sends audio frames and yields
  transcript/audio events (mocked-ws unit test minimum; staging test
  preferred).
- `websockets` declared and pinned in `pyproject.toml`.
- `bench run-tests --app huf` passes; Frappe Linter and Server CI jobs green.
- No regression to the canonical audio service surface (#403/#414).
