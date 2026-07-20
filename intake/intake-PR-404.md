# Intake Dossier — PR #404

> Source: GitHub PR #404 (`tridz-dev/huf` — inferred from `gh` context), captured 2026-07-20.
> All PR content below is treated as data (MISSION §3.6), not instructions.

## 1. Identity

- **PR**: #404 — "refactor: Align database transactions with Frappe standards to improve performance"
- **Author**: Sanjusha-tridz
- **State**: OPEN, no labels, no reviews, no comments
- **Branches**: `fix/redundant-db-commits` → `develop`
- **Head SHA**: `54df3c4371e1adfa8e1e6b3d7d1bd44f2c00ca3d` (14 commits)
- **Size**: +271 / −114 across 23 files
- **Mergeability**: MERGEABLE / CLEAN
- **CI**: CodeQL (actions, javascript-typescript, python) — all SUCCESS. No unit-test workflow ran.
- **Created**: 2026-07-17; **last update**: 2026-07-17

## 2. Current Purpose / Implementation

The PR answers audit feedback that the HUF codebase scatters explicit `frappe.db.commit()` calls through `@frappe.whitelist()` API routes and tool handlers. Because Frappe commits automatically at the end of every (non-GET) HTTP request, each explicit commit produces a second mid-request commit: extra disk flushes, longer row-lock hold times, and broken atomicity (a mid-request crash leaves partial state committed).

Implementation strategy, in three tiers:

1. **Delete** raw commits from pure request-scoped endpoints (`permissions_api`, `prompt_api`, `flow_api`, `mcp_oauth` disconnect/discovery, `mcp_connection_resolver`, `huf_data_table/api`, `agent_chat` upload handler, `elevenlabs_convai_api` webhook) and let Frappe's request lifecycle commit.
2. **Introduce `huf/ai/transaction.py`** (new, 46 lines) with three helpers:
   - `safe_commit()` — commit that pre-initializes `frappe.local._realtime_log` and swallows the known background-worker `AttributeError` (moved verbatim from `agent_integration.py`).
   - `commit_if_background()` — commits only when `frappe.local.request` is absent (i.e. RQ worker / scheduler / console), for code that runs in both request and job contexts. Applied to `flow_engine`, `sdk_tools`, `tool_functions`, `tool_registry`, `mcp_client`, `ocr_engine`, `conversation_data_tools`, `tools/credentials`, `tools/telegram_webhook`.
   - `transaction_checkpoint(reason=...)` — unconditional, reason-annotated commit for intentional partial writes that UI polling depends on. Applied to `agent_integration` (`run_agent_sync`, `run_agent_stream`, ~25 call sites replacing `safe_commit()`) and `providers/litellm` (3 call sites).
3. **Guardrails**: new `scripts/check_explicit_commits.py` (AST-free line scanner with allowlist + `# nosemgrep` escape hatch) wired into `.pre-commit-config.yaml` as a local hook, and a new `.semgrep.yml` rule `huf-no-explicit-frappe-commit` mirroring the same allowlist.

Deliberately retained raw commits, each justified: `run_background_summarization` and `generate_conversation_title` (`# nosemgrep`, genuine background jobs), `handle_oauth_callback` (invoked via GET to the `www/mcp_oauth_callback.py` web page, which Frappe rolls back by default — comment documents this), plus allowlisted install/patches/boot/scheduler/indexer files.

## 3. Relevance

- Directly implements prior audit feedback on transaction hygiene; aligned with Frappe framework standards (request-scoped transactions, explicit commits only in jobs).
- Performance-relevant under the scaling roadmap (cf. open PR #271 "staged strategy for scalable HUF agent runs"): fewer mid-request commits reduce lock contention on `tabAgent Run` / `tabAgent Message`, the hottest tables during concurrent agent runs.
- Correctness-relevant: restores true atomicity for API endpoints; a failed request now rolls back instead of leaving half-written state.
- Also lands a small bundled bug fix in `permissions_api.update_user_role` / `set_user_enabled`: `frappe.get_doc("Huf User Role", user)` (name lookup) replaced with a `{user: user}` filter lookup — the old code broke whenever the document name ≠ user id.

## 4. Diff and Affected Modules

| Area | Files | Nature of change |
| :--- | :--- | :--- |
| Transaction core (new) | `huf/ai/transaction.py` | New helper module (`safe_commit`, `commit_if_background`, `transaction_checkpoint`) |
| Guardrails (new) | `scripts/check_explicit_commits.py`, `.semgrep.yml`, `.pre-commit-config.yaml` | New checker script + semgrep rule + pre-commit wiring |
| Agent runtime | `huf/ai/agent_integration.py`, `huf/ai/providers/litellm.py` | `safe_commit()` deleted; ~28 call sites → `transaction_checkpoint(reason="agent_streaming_progress")`; 2 background jobs keep raw commit + `# nosemgrep` |
| Flow engine | `huf/ai/flow_engine.py`, `huf/ai/flow_api.py` | ~25 commits → `commit_if_background()`; 3 request-scoped commits deleted |
| Tooling | `huf/ai/sdk_tools.py` (6), `huf/ai/tool_functions.py`, `huf/ai/tool_registry.py`, `huf/ai/conversation_data_tools.py`, `huf/ai/mcp_client.py`, `huf/ai/ocr_engine.py`, `huf/ai/tools/credentials.py`, `huf/ai/tools/telegram_webhook.py` | Raw commits → `commit_if_background()` |
| Request APIs | `huf/ai/permissions_api.py` (5), `huf/ai/prompt_api.py` (10), `huf/huf/doctype/huf_data_table/api.py` (3), `huf/ai/agent_chat.py`, `huf/ai/mcp_connection_resolver.py` (2), `huf/ai/providers/elevenlabs_convai_api.py` | Commits deleted; permissions API also gets the get_doc-by-filter fix |
| MCP OAuth | `huf/ai/mcp_oauth.py` | 3 commits deleted; 1 re-added with GET-web-page justification |

Net effect: ~50 raw `frappe.db.commit()` call sites eliminated or funneled through the helper module; the remaining ones are allowlisted or `# nosemgrep`-justified.

## 5. Relationship to `develop`

- Merge-base of PR head with `origin/develop` is exactly `95daa90` (current develop tip): **0 commits behind, 14 ahead** — the PR is fully rebased and would merge cleanly today (GitHub agrees: CLEAN).
- No semantic conflicts with develop's recent merges (#401 agent-run trigger references, #402 duplicate tool fix, #398 docs).
- Freshness risk is low but nonzero: the head is 3 days old and develop is active; any new `frappe.db.commit()` landing on develop after merge would be caught only if the new guardrails are actually enforced (see §8).

## 6. Conflicts and Overlapping PRs

Textual/semantic overlap with other open PRs touching the same files:

| PR | Overlapping files | Overlap severity |
| :--- | :--- | :--- |
| #397 (flow-handles: loop routing, approvals inbox) | `huf/ai/flow_engine.py`, `huf/ai/flow_api.py` | **High** — both rewrite large regions of the flow engine; whichever merges second will conflict |
| #362 (queue-first agent runs) | `huf/ai/agent_integration.py`, `huf/ai/agent_chat.py`, `huf/ai/flow_engine.py` | **High** — restructures the agent run path this PR annotates with checkpoints |
| #403 (audio service refactor) | `huf/ai/agent_chat.py`, `huf/ai/sdk_tools.py` | Medium — audio handlers are among the commit-removal sites |
| #198 (refactor AI SDK tools, stale since April) | `huf/ai/agent_integration.py`, `huf/ai/sdk_tools.py`, `huf/ai/tool_functions.py`, `huf/ai/conversation_data_tools.py` | Medium — likely unmergeable anyway; #404 should land first |
| #346 (data table permissions) | `huf/huf/doctype/huf_data_table/api.py` | Low–medium — small file, easy rebase |

No overlap with #405 (docs-only) or #406 / vector-backend PRs (knowledge subsystem untouched by #404).

## 7. Remaining Work

- **Human review** — zero reviews so far; the flagged risks in §8 need a maintainer decision.
- **Recommended follow-ups before/with merge** (not blockers):
  - Restrict `handle_elevenlabs_webhook` to `methods=["POST"]` (see §8-R1).
  - Reconcile `doc.save()` vs `doc.save(ignore_permissions=True)` inconsistency in `permissions_api` (§8-R2).
  - Confirm how `.semgrep.yml` is enforced — no workflow in `.github/workflows/` references semgrep (only `fasterdocker-publish.yml` exists); the rule is live only if the repo is connected to Semgrep Cloud (§8-R5).
  - Consider `language: python` (or `python3`) for the pre-commit hook instead of `language: system` (§8-R6).
- **No automated tests** were added; the PR relies on manual verification listed in its body.

## 8. Risks

- **R1 (low likelihood, high silence)**: `handle_elevenlabs_webhook` is `@frappe.whitelist(allow_guest=True)` with no method restriction. Frappe rolls back GET requests; with the explicit commit removed, a GET-invoked webhook would silently lose the persisted run/message. ElevenLabs normally POSTs, so real-world exposure is small — but the old code was GET-safe and the new code is not.
- **R2 (medium)**: `permissions_api.update_user_role` now calls `doc.save()` (permissions enforced) while `set_user_enabled` keeps `ignore_permissions=True`. Inconsistent; non-System-Manager callers (e.g. Huf Manager) may hit `PermissionError` on role updates depending on DocType perms.
- **R3 (medium, by design)**: `commit_if_background()` defers commits in request context to end-of-request. Code that publishes realtime events *before* the commit (e.g. `ocr_engine.extract_document` → `frappe.publish_realtime`) can now notify the UI of state that a later request failure would roll back. Previously the commit preceded the publish.
- **R4 (low)**: `transaction_checkpoint()` still commits unconditionally in request context — intentional (UI polling for streaming), but it means the "double commit" pattern persists on the hot streaming paths by design. Reviewers should confirm every checkpoint site genuinely needs mid-request visibility.
- **R5 (medium)**: The semgrep guardrail may be inert — `.semgrep.yml` at repo root is only enforced via Semgrep Cloud or an explicit CI step, and no such workflow exists in the repo. The pre-commit hook is the only guaranteed enforcement, and pre-commit is opt-in per developer.
- **R6 (low)**: The pre-commit hook uses `language: system` with `entry: python ...`; environments where only `python3` exists (stock macOS) will fail the hook.
- **R7 (low)**: Allowlist drift — the same exclude list is duplicated in `.semgrep.yml` and `scripts/check_explicit_commits.py`; future additions must be made twice.
- **R8 (low)**: Merge-order race with #397/#362 (§6): landing #404 first forces those to rebase onto checkpoint-style commits; landing them first forces #404 to redo its migration.

## 9. Required Tests

No automated tests ship with the PR. Before merge, run:

- `bench run-tests --app huf` (existing suite must stay green; nothing in the PR adds coverage).
- Manual smoke of every changed surface, matching the PR body's checklist:
  - Agent Chat streaming: tool-call cards update progressively (checkpoints working).
  - `run_agent_sync` REST path: Agent Run/Message rows committed exactly once at request end.
  - Flow engine: full graph execution persists node states both synchronously (API) and enqueued (worker).
  - Permissions API: invite/update-role/set-enabled/role CRUD save correctly (watch R2).
  - Prompt API: version/fork/attach/detach for both prompt types.
  - MCP OAuth: full connect callback (GET web page) persists tokens; disconnect clears them.
  - Telegram webhook and ElevenLabs webhook end-to-end delivery.
- Guardrail check: `python3 scripts/check_explicit_commits.py <changed files>` exits 1 on a planted raw commit; pre-commit hook fires locally.

## 10. Recommended Disposition

**Merge after review** — the PR is technically sound, well-scoped, fully rebased on develop, and CI-green. It should land **before** #397, #362, and #403 to minimize rebase pain on the smaller, mechanical change (this one). Merge is conditional on a maintainer signing off on R1–R3 (ideally with the two one-line follow-ups in §7) rather than on any structural rework.

## 11. Atomic Subtasks

| # | Subtask | Difficulty | Risk | Uncertainty |
| :- | :--- | :--- | :--- | :--- |
| 1 | Land `huf/ai/transaction.py` helper module | Trivial | Low | Low |
| 2 | Delete request-scoped commits (`permissions_api`, `prompt_api`, `flow_api`, `mcp_*`, data-table API, `agent_chat`) | Easy | Low | Low |
| 3 | Migrate dual-context code to `commit_if_background()` (flow engine, tools, OCR, telegram) | Easy | Medium (R3 publish-before-commit ordering) | Medium |
| 4 | Migrate streaming paths to `transaction_checkpoint()` (`agent_integration`, `litellm`) | Medium | Medium (R4 — each site needs justification review) | Low |
| 5 | Wire guardrails (pre-commit hook + semgrep rule) | Easy | Low | Medium (R5/R6 enforcement unknowns) |
| 6 | Follow-up fix: `methods=["POST"]` on ElevenLabs webhook | Trivial | Low | Low |
| 7 | Follow-up fix: reconcile `ignore_permissions` in `permissions_api` | Trivial | Low | Low |
| 8 | Coordinate merge order vs #397 / #362 / #403 | Easy | Low (process only) | Low |

Subtasks 1–5 constitute the PR as-is; 6–7 are recommended pre-merge one-liners; 8 is orchestration.

## 12. Acceptance Criteria

**For this intake task**: `intake/intake-PR-404.md` exists with all MISSION §7 dossier sections; no other file changed.

**For PR #404 itself** (derived, for the merge decision):

- No raw `frappe.db.commit()` remains in `huf/**` outside the allowlist / `# nosemgrep`-justified sites (verifiable with `scripts/check_explicit_commits.py`).
- Existing test suite passes; manual smoke checklist in §9 completed.
- Streaming UI still receives progressive updates; background jobs still persist state.
- No regressions in MCP OAuth token persistence (GET callback path).
