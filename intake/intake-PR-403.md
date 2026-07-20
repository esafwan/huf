# Intake Dossier — PR #403

**Title:** refactor(audio): canonical audio service with chat/API/tool/trigger wrappers
**Author:** esafwan (commits also from Sanjusha-tridz) · **State:** OPEN (not draft) · **Base:** `develop` · **Head:** `tridz-dev:feature/audio-service-refactor` @ `99e47cde`
**Size:** +1643 / −896 across 26 files, 27 commits · **Created:** 2026-07-16 · **Last push:** 2026-07-17
**GitHub merge status:** MERGEABLE / CLEAN · **Compare:** 27 ahead, **0 behind** `develop` (merge-base = `origin/develop` tip `95daa90`)
**CI:** CodeQL suites pass (only CI configured; no unit-test workflow) · **Reviews:** 1 approval (shzdb)
**Intake date:** 2026-07-20 · **Mode:** read-only intake per MISSION §7

---

## 1. Current purpose and implementation

The PR unifies HUF's fragmented audio/STT code paths into a single canonical backend service and re-routes every audio entry point through it. Verified against the diff (head `99e47cde` vs `origin/develop`):

1. **New canonical service — `huf/ai/audio_service.py` (786 lines, new).** Exposes:
   - `save_audio_upload()` — base64 audio upload with guardrails: 25 MB cap (`MAX_AUDIO_FILE_SIZE`), extension/MIME allowlists (`ALLOWED_AUDIO_EXTENSIONS` / `ALLOWED_AUDIO_MIME_TYPES`), strict base64 decode with clear `frappe.throw` errors.
   - `is_audio_file()` / `validate_audio_filename()` / `decode_audio_base64()` — shared classification and validation helpers.
   - `resolve_stt_config()` — three-tier STT resolution: explicit `model` param → `Agent.stt_model` → provider default; prefers `AI Model` records whose `modalities` include `Transcription`; Google-family providers default to `gemini/gemini-2.5-flash`; **unknown providers now raise a clear error instead of silently falling back to whisper-1**.
   - `transcribe_audio_file()` — pure transcription via LiteLLM (Gemini/Google/Vertex multimodal adapter preserved and fixed to send `input_audio` content blocks instead of the old broken `image_url` hack); **no Agent Message creation, no socket events**.
   - `create_audio_user_message()` — message persistence (kind=Audio, `voice_message`, `stt_model`, processing `status`) split out from transcription.
   - `resolve_local_audio_path()` / `import_local_audio()` — server-side audio drops (scp/wget): absolute-path-only, `os.path.realpath` symlink resolution, must live under `sites/<site>/private/audio_imports` or site-config `audio_import_dirs`, then re-validated against extension and size guardrails.
2. **New public API — `huf/ai/audio_api.py` (132 lines, new).** Whitelisted `transcribe()` (no guest) accepting `file_id`, `file_url`, `b64data`+`filename`, or `file_path`; `file_path` is gated by `frappe.only_for("System Manager")`; `create_message` is opt-in against a conversation.
3. **Compatibility wrappers.** `sdk_tools.handle_transcribe_audio` and `agent_chat.upload_audio_and_transcribe(_web)` keep their signatures and response shapes (`text` key preserved) and delegate upload/STT/message work to the service. `sdk_tools.py` shrinks by ~250 net lines (the old inline STT implementation and `_resolve_stt_config`/`_get_default_stt_model` become delegating aliases).
4. **Chat attachment pipeline** (`agent_chat.py`, +306/−~150). Audio files pass the upload gate whenever the agent has a resolvable transcription config; `prepare_message_with_file_web` / `upload_file_and_process(_web)` transcribe via the service instead of OCR, stamp `voice_message`/`stt_model`/`status` on the message, inject the transcript into `content`, and pass `skip_user_message=True` to prevent duplicate text messages.
5. **Doc-event triggers** (`agent_hooks.py`, +54/−~10). Audio attachments on `Agent Trigger` were previously routed to OCR and never transcribed; they are now detected via `is_audio_file`, transcribed through the service, and appended to the run prompt under `Attached Audio Transcript(s)`. Errors are logged and skipped (fail-open for the rest of the run).
6. **Legacy deprecation/removal.**
   - `transcription_handler.py`: `execute_provider_capability` and `handle_speech_to_text` reduced to shims emitting `DeprecationWarning` → use `audio_service`. After the PR, **nothing imports `transcription_handler`** (develop's only importer was `agent_chat.py`, which now imports `audio_service`).
   - `GroqSettings.transcribe_audio`, `OpenAISettings.transcribe_audio`, `OpenAISettings.text_to_speech` deleted (≈190 lines removed). Verified: no remaining callers anywhere in the repo at the PR head.
7. **Tool seeding** (`install.py`). `create_transcribe_audio_tool()` gains a `file_path` parameter and now **wipes and re-creates the tool's parameter child table on every run** (`tool_doc.set("parameters", [])` then re-append). Runs from both `after_install` and `after_migrate`.
8. **Frontend (17 files).** 180 s default mic recording cap (`maxDurationSeconds`, `speech-input.tsx`); `preferServerStt` prop forcing server-side STT over browser dictation, with a badge when falling back; chat attachment picker accepts audio (`fileTypeUtils.ts` audio branch); user voice messages render with an AudioPlayer + collapsible transcript (`ChatMessage.tsx`, `chatMessageList.mappers.ts`, `types.ts`); `stt_model` relabeled "Audio Transcription Model" and Transcription/legacy "Speech to Text" tool types displayed as "Audio Transcription"; deprecation notices on OpenAI/Groq settings tabs; `TriggerDocEventExtras` (prompt field + file attachments) wired into `TriggerModal` — it existed but was never rendered, so Doc Event triggers could not be configured with attachments from the React UI.

Audio entry paths after the PR (from the PR body, confirmed in code): public API `huf.ai.audio_api.transcribe`; chat attachment upload; doc-event trigger attachments; chat mic recording; server filesystem drops (`file_path`, System Manager only).

## 2. Whether the PR is still relevant

**Yes, fully.** The head is 0 commits behind `develop` (merge-base is literally the current `origin/develop` tip `95daa90`), so nothing on develop has overtaken it. The problems it fixes are live on develop today, verified in this worktree:

- STT logic is duplicated across `sdk_tools.py` (`handle_transcribe_audio` with inline message/socket side effects), `agent_chat.py` (its own upload/transcribe paths importing the now-orphaned `transcription_handler`), and per-provider settings doctypes (`OpenAISettings.transcribe_audio`, `GroqSettings.transcribe_audio`).
- Doc-event audio attachments are mis-routed to OCR (`agent_hooks.py` routes every non-image file to `handle_ocr_document`), so audio triggers never get transcripts.
- `TriggerDocEventExtras` is dead code in the React UI — trigger attachments unconfigurable from the frontend.
- No duration cap on mic recording; failed/empty transcription produces no user feedback.

The refactor also matches the documented direction (per the PR, the `refactor-audio` track plan) and AGENTS.md's description of a fragmented STT landscape. It is the only open PR touching audio.

## 3. Current diff and affected modules

| File | +/− | Module | Change |
|---|---|---|---|
| `huf/ai/audio_service.py` | +786 (new) | AI backend | Canonical audio service (upload, STT resolution, transcription, message creation, local-path import) |
| `huf/ai/audio_api.py` | +132 (new) | AI backend | Whitelisted `transcribe` endpoint (no guest; `file_path` = System Manager) |
| `huf/ai/agent_chat.py` | +306/−~150 | Chat backend | All audio paths delegate to service; audio accepted in attachment pipeline; skip-user-message de-dup |
| `huf/ai/sdk_tools.py` | +73/−~280 | Tool bridge | `handle_transcribe_audio` becomes thin wrapper; STT helpers become aliases |
| `huf/ai/agent_hooks.py` | +44/−10 | Doc events | Audio attachments transcribed into run prompt; excluded from OCR path |
| `huf/ai/transcription_handler.py` | −~150 | Legacy | Both dispatchers reduced to DeprecationWarning shims |
| `huf/huf/doctype/groq_settings/groq_settings.py` | −110 | DocType controller | `transcribe_audio` removed |
| `huf/huf/doctype/openai_settings/openai_settings.py` | −126 | DocType controller | `transcribe_audio` / `text_to_speech` removed |
| `huf/install.py` | +40/−34 | Install/migrate | `transcribe_audio` tool gains `file_path` param; params now reset-and-recreated |
| 17 frontend files | +~500/−~200 | React UI | Mic cap, server-STT preference, audio attachments, voice-message player, naming, trigger modal wiring, API types |

Notable absences: **no DocType JSON changes** (all fields used — `Agent.stt_model`, `AI Model.modalities`, `Agent Message.status/stt_model/voice_message`, `Agent Trigger.prompt_field` — already exist on develop, verified); **no test files** (see §7.1); **no hooks.py changes**; no new dependencies. A stray `MAP.md` was added and then deleted within the PR — net zero.

## 4. Relationship to current `develop`

- Merge-base `95daa90` = current `origin/develop` tip; head is **27 ahead / 0 behind**. The branch was rebased onto develop on 2026-07-17 and nothing has landed since.
- Local `git merge-tree --write-tree origin/develop 99e47cde` merges **cleanly with zero conflicts**, matching GitHub's MERGEABLE/CLEAN.
- The local clone's `feature/audio-service-refactor` branch pointer is stale (`e6b57bc`, 19 commits behind the PR head) — any work must fetch/use `99e47cde` (`refs/pull/403/head`), not the local branch ref.
- All symbols the PR relies on from develop (`modalities` on AI Model, `stt_model` validation in `agent.py`, `voice_message`/`status` on Agent Message, `prompt_field` on Agent Trigger) exist at the merge-base.

## 5. Conflicts, dependencies, and overlapping PRs

Verified by fetching each overlapping head and running `git merge-tree --write-tree <pr403-head> <other-head>`:

| PR | Overlap | Verified result |
|---|---|---|
| **#362** `feat: queue-first agent runs` (OPEN, MERGEABLE, base develop, active 2026-07-17) | 11 shared files incl. `agent_chat.py`, `agent_hooks.py`, `sdk_tools.py`, `ChatInput.tsx`, `types.ts`, `agentApi.ts`, `chatApi.ts` | **Textual CONFLICTS in 4 files**: `huf/ai/agent_chat.py`, `huf/ai/agent_hooks.py`, `frontend/src/components/chat/ChatInput.tsx`, `frontend/src/components/chat/types.ts`. Both PRs rewrite the same chat upload/send paths. **Land order matters; whichever lands second needs a real rebase with conflict resolution, not a trivial one.** |
| **#404** `refactor: Align database transactions with Frappe standards` (OPEN, MERGEABLE, active 2026-07-20; follow-up #410 also open) | `agent_chat.py` (removes `frappe.db.commit()` inside `upload_audio_and_transcribe_web`), `sdk_tools.py` (commit→`commit_if_background()` at 5 sites, two of them inside the transcribe region) | **Textual CONFLICTS in 2 files**: `huf/ai/agent_chat.py`, `huf/ai/sdk_tools.py`. PR-403 rewrites the exact functions #404 de-commits. Same land-order constraint. |
| **#198** `refactor: AI SDK Tools` (OPEN, **CONFLICTING**, stale since 2026-04-20) | `sdk_tools.py`, `install.py` | Stale and already unmergeable against develop; a broad sdk_tools refactor colliding with PR-403's sdk_tools rewrite. Recommend park/close via its own intake — PR-403 supersedes the STT portion. |

No overlap with the other active PRs (#397/#408 flow fixes, #340/#409 security gating, #407 test-framework migration — zero shared files). No dependencies on other PRs; no new packages; no hooks/patch changes.

**Practical sequencing:** #362 and #404 are both CLEAN against develop today and both conflict with #403. Decide an explicit order (recommend: land the smaller/mechanical #404 first, then #362, then rebase #403; or land #403 first and let the others rebase — but #403 has the larger conflict surface, so first-is-cheaper for it). Do not merge any two of the three without a rebase in between.

## 6. Findings already addressed elsewhere

None on develop — develop has not touched the audio subsystem. Partial overlap in intent only with stale PR #198 (sdk_tools refactor; see §5). The doc-event audio mis-routing, trigger-modal wiring, and legacy provider-settings removal are addressed by no other open PR.

## 7. Remaining work

1. **The PR ships zero tests — its own test suite was deleted before the final push.** The PR body advertises `huf/tests/test_audio_service.py` (25 tests) and `huf/tests/test_doc_event_audio.py` (10 tests), "all pass". But the final commit `99e47cde` ("chore: removed test files") deleted the entire `huf/tests/` package — four files, 1616 lines: `test_audio_service.py`, `test_chat_audio_upload.py`, `test_doc_event_audio.py`, `test_local_audio_path.py` (plus `__init__.py` and a stray `MAP.md`). The body is now stale, and a 786-line new security-sensitive module lands uncovered. The tests are recoverable from history (parent commits, e.g. `6d0252879`/`a8619d22`), were written to run without a bench (frappe/LiteLLM mocked), and should be restored — either in `huf/tests/` (new package; note repo convention is per-module `tests/` dirs and per-doctype `test_*.py`) or relocated to match convention.
2. **PR body is stale** re tests (claims they exist and pass). Must be corrected before merge.
3. **Merge-order decision + rebase** vs #362 and #404 (§5). Conflict resolution will be non-trivial in `agent_chat.py` (both PRs rewrite the same functions).
4. **Decide the fate of `transcription_handler.py`**: after the PR it has no importers; it is kept as deprecation shims. Either keep (fine, cheap) or delete and note the breaking change for any external app importing it.
5. **`install.py` parameter wipe**: the tool upsert now clears and re-creates the `transcribe_audio` tool's parameter child table **on every migrate** — any user-customized parameters on that tool are silently lost. Consider merge-not-replace semantics, or document the behavior.
6. **AGENTS.md drift**: the doc's STT section (`speech_to_text.py` — a module that does not exist on develop or the PR head) and tool descriptions should be updated to describe `audio_service.py`/`audio_api.py` after landing. (The `speech_to_text.py` drift predates this PR; the PR widens it.)
7. Frontend: re-run `yarn typecheck`/lint on the final head after any rebase (reported passing pre-push).

## 8. Frappe-standard concerns

- **No DocType JSON changes → no schema migration needed**; `bench migrate` is still required to pick up new Python modules and to run `after_migrate` (tool param upsert).
- **Whitelisted endpoints**: new `audio_api.transcribe` correctly denies guest and gates `file_path` behind `frappe.only_for("System Manager")` — matches repo security posture.
- **`frappe.log_error` calls use keyword args** (`title=`, `message=`) so long provider errors land in the message body, not the 140-char title column (fixes a live `DataError 1406`) — good Frappe hygiene, worth copying elsewhere.
- **`install.py` runs in both `after_install` and `after_migrate`**; the parameter reset semantics (§7.5) are the only non-idempotent-by-intent surprise.
- **Deprecation pattern**: `warnings.warn(..., DeprecationWarning)` in `transcription_handler` — note Frappe benches often run with warnings filtered; the notice may never be seen. A `frappe.logger().warning` would be more visible, but this is cosmetic.
- **Import of `audio_service` inside function bodies** in `agent_hooks.py` avoids circular imports — consistent with existing style in that file.
- **Doc-event transcription is synchronous** inside `run_agent_for_doc` (a background job): a 25 MB audio file through a remote STT API adds latency to the trigger job, but it is already queue-bound, so acceptable; per-file failures are logged and skipped (fail-open).

## 9. Security, migration, compatibility, and regression risks

**Security (net positive):**
- New upload surface is guarded: strict base64, 25 MB cap, extension **and** MIME allowlists, no guest access on the new API.
- Server `file_path` access is System-Manager-only and confined by realpath to `private/audio_imports` + site-config `audio_import_dirs`; traversal and symlink escapes are handled correctly (`real_path == root or startswith(root + os.sep)`). Residual note: the boundary is only as tight as whatever writes to those directories; and `audio_import_dirs` in site config silently widens it — should be documented for operators.
- Removing per-provider settings methods deletes two parallel, less-audited transcription stacks.

**Compatibility / regression risks:**
- **Breaking for external consumers** (if any): `OpenAISettings.transcribe_audio/text_to_speech`, `GroqSettings.transcribe_audio` are deleted, not shimmed. No in-repo callers remain (verified), but any other Frappe app or Server Script calling them breaks on upgrade. Flag in release notes.
- **Unknown-provider STT now raises** instead of falling back to `whisper-1` — agents on exotic providers that previously "worked" via the fallback will now fail loudly. Intended, but a behavior change.
- **Doc-event audio behavior change**: audio attachments stop going through OCR and are transcribed instead; prompts now contain an `Attached Audio Transcript(s)` section. Any trigger authored against the old (broken) OCR-of-audio behavior changes output.
- **Message-flow change in chat**: audio uploads now stamp `kind=Audio`, inject transcript into `content`, and skip the duplicate user message; the frontend maps new `stt_model`/`status` fields. Backend and frontend must land together (they are in one PR — fine).
- **Gemini adapter change** (`input_audio` blocks): fixes current LiteLLM; older pinned LiteLLM versions could behave differently — verify the bench's LiteLLM version during smoke testing.
- **Tool param wipe on migrate** (§7.5): silent loss of user customization on the `transcribe_audio` tool.

**Migration:** none beyond standard `bench migrate`; no fixtures, no patches, no custom fields.

## 10. Required tests

**Automated (restore, then extend):**
- Recover the deleted suites from history (`huf/tests/test_audio_service.py`, `test_doc_event_audio.py`, `test_chat_audio_upload.py`, `test_local_audio_path.py` — 35+ cases per the body covering upload guardrails, STT-resolution priority, side-effect-free transcription, API input validation, local-path traversal/symlink safety) and confirm they pass. Decide placement: `huf/tests/` (as written) vs repo-conventional locations.
- Add coverage for the new behaviors that postdate the deleted tests: `create_audio_user_message` status stamping, `skip_user_message` de-dup, `preferServerStt` path (frontend), trigger-modal attachment round-trip.
- Frontend: `yarn typecheck` + lint clean; note PR-407 (FrappeTestCase migration, open) will change test base-class conventions — restored tests should follow whatever #407 establishes.

**Manual smoke (bench required; environment reservation needed):**
1. All five audio entry paths: API `transcribe` (file_id, b64, and System-Manager `file_path` incl. traversal/symlink rejection), chat attachment upload, doc-event trigger with audio attachment, mic recording → 180 s cap → transcribe → send, server drop → `import_local_audio`.
2. Cross-provider: OpenAI whisper, a Gemini/Google model (`gemini-2.5-flash` adapter), an unknown provider (must raise clearly).
3. Permission checks: non-System-Manager `file_path` refused; guest refused.
4. Regression: non-audio attachments still OCR; image attachments unchanged; existing `transcribe_audio` agent tool works with old param set.
5. Post-migrate: `transcribe_audio` tool has the `file_path` param; confirm the param-wipe behavior is accepted (§7.5).

## 11. Recommended disposition

**Repair** — do not merge as-is, but the fix is small and bounded. The implementation is complete, verified, CLEAN (0 behind), approved, and security-conscious; the only blocking defects are self-inflicted and cheap: (a) the final commit deleted the entire test suite while the body still advertises it — restore the tests from history and re-verify; (b) an explicit land-order decision vs #362 and #404 with a real rebase for whichever lands later; (c) PR body correction. Everything else (transcription_handler fate, install.py param wipe, AGENTS.md) is follow-up, not blocking. Do **not** replace or re-author: the architecture (one service, thin wrappers everywhere) is right and the diff is disciplined.

## 12. Phases and atomic subtasks

Legend — Difficulty: trivial / easy / medium · Risk: low / medium / high · Uncertainty: low / medium / high · Type: fix / test / docs / chore

**Phase A — sequencing and land-readiness**
- **A1. Land-order decision for #404, #362, #403** (recommended: 404 → 362 → 403; #403 first is also defensible and cheaper for 403). Difficulty: trivial · Risk: low · Uncertainty: low · Type: chore
- **A2. Rebase `feature/audio-service-refactor` onto develop after the predecessors land; resolve conflicts** in `agent_chat.py`, `agent_hooks.py`, `sdk_tools.py`, `ChatInput.tsx`, `types.ts` (exact set depends on order; conflicts verified present vs both). Must use PR head `99e47cde`, not the stale local branch ref. Difficulty: medium · Risk: medium · Uncertainty: medium · Type: chore

**Phase B — close the gaps (parallel, disjoint files)**
- **B1. Restore the deleted audio test suites** from commit history (parent of `99e47cde`), adapt placement to repo convention / #407's base class, and make them pass. Difficulty: easy · Risk: low · Uncertainty: low (files exist verbatim in history) · Type: test
- **B2. Frontend verification**: `cd frontend && yarn typecheck` + lint on the rebased head. Difficulty: easy · Risk: low · Uncertainty: low · Type: test
- **B3. Fix `install.py` param wipe** (merge missing params instead of clear-and-recreate) or document the behavior. Difficulty: easy · Risk: low · Uncertainty: low · Type: fix
- **B4. Decide `transcription_handler.py` fate** (keep shims or delete + release-note). Difficulty: trivial · Risk: low · Uncertainty: low · Type: chore
- **B5. Update stale PR body** (test claims) and **AGENTS.md** audio/STT sections (audio_service, audio_api, five entry paths, removal of provider-settings methods). Difficulty: easy · Risk: low · Uncertainty: low · Type: docs

**Phase C — verify & land**
- **C1. Bench smoke per §10** (needs environment reservation; includes security probes for `file_path`). Difficulty: medium · Risk: low · Uncertainty: medium (LiteLLM version-dependent Gemini adapter) · Type: test
- **C2. Final review (different model family than implementer per MISSION §8) + merge**; release notes: deleted provider-settings methods, unknown-provider STT now raises, `bench migrate` required. Difficulty: trivial · Risk: low · Uncertainty: low · Type: chore
- **C3. Post-merge housekeeping**: recommend park/close on stale #198 (superseded in the STT area). Difficulty: trivial · Risk: low · Uncertainty: low · Type: chore

### Dependency graph

```
A1 (order decision) ──► A2 (rebase #403) ──► C1 ──► C2 ──► C3
B1 (restore tests) ─────────────────────────► C1
B2 (typecheck, post-A2) ────────────────────► C1
B3, B4, B5 ──► (before C2; independent of each other)
```

- B1/B3/B4/B5 are mutually independent and mostly independent of A2 (B1 touches `huf/tests/`, outside all conflict zones) — may run in parallel; max two implementation workers on this PR per MISSION §7.
- B2 must run after A2 (checks the rebased tree).
- C1 requires A2 + B1 (tests present) + B2 (frontend green). C2 requires C1 green plus B3–B5 resolved or consciously deferred. C3 is post-merge.

## 13. Acceptance criteria

1. `intake/intake-PR-403.md` exists with all MISSION §7 dossier sections — satisfied by this document.
2. No repository file other than the dossier was created or modified (read-only intake).
3. Every factual claim in §§1–6 is traceable to: the PR diff (head `99e47cde` vs merge-base `95daa90`), `gh pr view 403` metadata, local `git merge-tree` conflict checks against the heads of #362 and #404, or grep-verified facts in this worktree (field existence on develop, absent importers/callers, deleted test files in commit `99e47cde`).

---

*Prepared in read-only intake mode. All PR content treated as data per MISSION §3.6.*
