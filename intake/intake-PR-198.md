# Intake Dossier — PR #198: `refactor: AI SDK Tools`

> Intake worker: w-1784523331-c68699 · Date: 2026-07-20 · Branch analyzed: `refactor/refactor-ai-sdk-tools` @ `d65fe1d446ba5225f94166441a3572fc744d8ed0`

## 1. Current Purpose / Implementation

**PR metadata:** Open, **Draft**, author `esafwan`, base `develop`, created 2026-03-10, last updated 2026-04-20 (~3 months stale). No reviews, no comments, **no CI checks reported** on the head branch.

**Stated purpose:** Break up `huf/ai/sdk_tools.py` — a ~2,682-line "god module" — into focused modules under `huf/ai/handlers/`, eliminate duplicated tool-type dispatch logic, and remove dead code.

**Actual implementation (from the diff):**

- Splits `sdk_tools.py` (2,682 → 444 lines) into:
  - `huf/ai/handlers/crud.py` (532 lines) — document CRUD tool handlers
  - `huf/ai/handlers/media.py` (1,129 lines) — image generation, TTS, STT, OCR
  - `huf/ai/handlers/conversation_data.py` (135 lines) — conversation memory tools
  - `huf/ai/handlers/agent_runner.py` (43 lines) — `Run Agent` tool
  - `huf/ai/media_utils.py` (216 lines) — shared media boilerplate
  - `huf/ai/tool_types.py` (47 lines) — consolidated tool-type→handler mapping
- Slimmed `sdk_tools.py` keeps backward-compatible re-exports.
- Deletes `huf/ai/conversation_data_tools.py` (redundant module, −121 lines).
- Renames `cilent_side_tool.py` → `client_side_tool.py` (typo fix).
- Removes duplicate `attach_file_to_document` definition in `tool_functions.py` (−31 lines).
- Updates `agent_integration.py`, `flow_tool_executor.py`, `install.py` import/reference paths.
- Adds `REFACTOR_PLAN.md` (599 lines) **at repo root** — a planning document.
- **Bundled, unrelated feature:** adds a `report_name` Link field to `Agent Tool Function` and moves `Get Report Result` out of the `reference_doctype` `depends_on` list; also strips two `create:0/delete:0` permission lines from the doctype JSON.

## 2. Relevance

- **Core problem is still live.** `sdk_tools.py` on current `develop` is still ~2,564 lines with 25 `types ==` dispatch branches — the modularization has not been done by anyone else.
- **Partially superseded.** Several of the PR's sub-fixes already landed on `develop` independently:
  - `cilent_side_tool.py` → `client_side_tool.py` rename: **already on develop**.
  - Duplicate `load_conversation_data` tool registration: fixed by merged PR #402 (`514649a`).
  - `flow_tool_executor.py` duplicated dispatch chain: no longer present on develop (only 2 narrow `tool_type ==` checks remain).
  - Duplicate `attach_file_to_document` in `tool_functions.py`: **still duplicated on develop** (lines 393 and 500) — this fix is still valuable.
- The bundled `report_name` doctype field is **not on develop** and is a separate concern that should not ride a refactor.

## 3. Diff and Affected Modules

`+3,112 / −2,870` across 18 files (vs merge-base `2aca816`):

| Area | Files | Nature |
|---|---|---|
| AI tool wiring | `huf/ai/sdk_tools.py`, `huf/ai/tool_types.py`, `huf/ai/__init__.py` | Heavy rewrite + new module |
| New handlers | `huf/ai/handlers/{__init__,crud,conversation_data,media,agent_runner}.py`, `huf/ai/media_utils.py` | All new |
| Tool infra | `huf/ai/tool_functions.py`, `huf/ai/conversation_data_tools.py` (deleted), `huf/ai/flow_tool_executor.py`, `huf/ai/agent_integration.py` | Dedup + import updates |
| Setup | `huf/install.py` | Import path updates |
| Doctype | `agent_tool_function.json/.py` | Unrelated feature (`report_name`) + permission tweak |
| Docs/plan | `REFACTOR_PLAN.md` (repo root) | Should not ship at root |
| Rename | `cilent_side_tool.py` → `client_side_tool.py` | Already on develop |

Affected runtime surface: every agent tool invocation path (`create_agent_tools`, all `handle_*` handlers), flow-engine tool execution, app install (`install.py`), and DocType schema (migration-relevant JSON change).

## 4. Relationship to `develop`

- Merge-base: `2aca816` — `develop` is **645 commits ahead**; the PR branch carries 38 commits of its own (including a "Merge branch 'develop'" that creates multiple merge bases / criss-cross history).
- GitHub reports: **mergeable = CONFLICTING, mergeStateStatus = DIRTY**.
- Confirmed conflicts via `git merge-tree` against current `develop` (`95daa90`):

| File | Conflict type |
|---|---|
| `huf/ai/conversation_data_tools.py` | modify/delete (PR deletes; develop modified) |
| `huf/ai/sdk_tools.py` | content |
| `huf/ai/providers/litellm.py` | content (stale branch copy vs moved-on develop) |
| `huf/huf/doctype/agent/agent.json` | content |
| `huf/huf/doctype/agent_message/agent_message.json` | content |
| `huf/huf/doctype/agent_tool_function/agent_tool_function.json` | content |
| `huf/install.py` | content |

Auto-merges cleanly: `agent_integration.py`, `flow_tool_executor.py`, `tool_functions.py`, `agent_chat.py`, `agent_tool_function.py`, `CLAUDE.md`.

- **Security drift is the critical hazard:** develop's `sdk_tools.py` now carries `PermissionAwareToolRegistry`, guest doctype pinning (`_GUEST_DOCTYPE_PINNED_TYPES`), and recent guest-surface hardening (e.g. PR #411, task/SEC-gap1-fix). The branch partially absorbed these via its develop-merge (4 matches remain in its re-export layer), but any re-application of the refactor must preserve the *current* security gating, not the branch's snapshot.

## 5. Overlapping PRs

| PR | Overlap |
|---|---|
| **#403 / #414** (audio service refactor, rebased) | Touch `huf/ai/sdk_tools.py` and the same media/TTS/STT surface this PR moves into `handlers/media.py` — **direct collision; sequence carefully** |
| **#404** (redundant db commits) | Touches `conversation_data_tools.py` (which #198 deletes) and other `huf/ai/*` files |
| **#402** (merged) | Fixed the duplicate `load_conversation_data` registration #198 also addressed — already superseded |
| **#175** (flow backend integration) | Touches `flow_tool_executor.py` |
| **#407** (test-runner migration) | Test infrastructure the repair work will depend on |

## 6. Remaining Work (to make the intent land)

1. Re-derive the refactor onto current `develop` — the 645-commit drift and criss-cross history make a plain merge/rebase of the stale branch the wrong vehicle.
2. Drop already-landed pieces (client_side_tool rename, conversation-data dedup, flow executor mapping).
3. Re-apply modularization preserving current security hardening verbatim.
4. Split the unrelated `report_name` doctype feature into its own PR.
5. Remove `REFACTOR_PLAN.md` from the diff (or relocate under `docs/`).
6. Full verification: import parity, tool registration parity, test suite.

## 7. Risks

- **Security regression (high):** rewriting `sdk_tools.py` from the stale snapshot could silently drop `PermissionAwareToolRegistry` / guest-pinning / SEC-gap1 fixes.
- **Merge conflicts (high):** 7 conflicting files incl. two doctype JSONs with schema/migration implications.
- **Behavioral drift (medium):** 4 months of develop-side fixes inside the 2,564-line module must be re-homed into handlers; any missed hunk is a silent revert.
- **Collision with active work (medium):** audio service refactor (#403/#414) rewrites the same media-handler surface — landing both uncoordinated guarantees conflicts.
- **Scope creep (low):** `report_name` feature and permission-JSON tweak are unreviewed riders on a refactor.
- **No safety net (medium):** zero CI checks, zero reviews on the PR; test coverage for tool handlers is thin.

## 8. Required Tests

- `python -m compileall huf/ai` and import check: `from huf.ai import sdk_tools` plus each new handler module.
- **Parity check:** `create_agent_tools(agent)` returns the same tool set/names before vs after; every `Agent Tool Function` `types` option still resolves to a handler.
- `bench run-tests` for the huf app (depends on the test-runner fix in #407), focused on tool execution, conversation data tools, and media/STT/TTS paths.
- Manual smoke of one tool per handler family: CRUD, `Get Report Result`, `Run Agent`, `generate_image`, `generate_audio`, STT, `ocr_document`, conversation-data get/set/load.
- Verify guest-permission gating still rejects unpinned doctypes after the rewrite (security regression test).
- Doctype migration check: `bench migrate` on a site with existing `Agent Tool Function` records.

## 9. Recommended Disposition

**Repair-by-reimplementation, not merge.** Close-or-supersede the stale draft branch; treat its diff and `REFACTOR_PLAN.md` as the blueprint for a fresh, develop-based refactor executed in atomic subtasks. Keep the `report_name` feature as a separate PR. Coordinate sequencing with #403/#414 (land the audio service refactor first, then re-home media handlers on top of it).

## 10. Atomic Subtasks

| # | Subtask | Difficulty | Risk | Uncertainty |
|---|---|---|---|---|
| 1 | Cherry-pick still-valid micro-fixes onto develop: remove duplicate `attach_file_to_document` in `tool_functions.py` | S | Low | Low |
| 2 | Extract `tool_types.py` mapping on current develop; point `sdk_tools.py` dispatch at it | S | Low | Low |
| 3 | Extract CRUD handlers → `handlers/crud.py` with re-export shim | M | Medium | Low |
| 4 | Extract conversation-data handlers; reconcile deletion of `conversation_data_tools.py` with develop's post-#402/#404 state | M | Medium | Medium |
| 5 | Extract media handlers → `handlers/media.py` + `media_utils.py`, **after** #403/#414 lands | L | High | Medium |
| 6 | Extract agent-runner handler → `handlers/agent_runner.py` | S | Low | Low |
| 7 | Slim `sdk_tools.py` to dispatcher + re-exports; verify backward-compatible imports (`install.py`, `agent_integration.py`, flow engine) | M | Medium | Low |
| 8 | Split `report_name` doctype field + depends_on change into standalone PR (exclude permission-JSON churn) | S | Low | Low |
| 9 | Parity + security-gating verification suite; full test run | M | Medium | Low |
| 10 | Decide fate of `REFACTOR_PLAN.md` (docs/ or drop) and close the stale draft PR | S | Low | Low |

## 11. Acceptance Criteria (for the eventual repair)

- All current `develop` security gating (`PermissionAwareToolRegistry`, guest doctype pinning, SEC-gap1 fixes) preserved byte-for-byte in behavior.
- `sdk_tools.py` reduced to wiring/re-exports; no handler logic left in it; public import paths unchanged.
- Tool registration parity: identical tool set for a representative agent before/after.
- `bench run-tests` green; smoke tests per handler family pass; `bench migrate` clean on existing data.
- No unrelated features (doctype changes) in the refactor PR; `REFACTOR_PLAN.md` not at repo root.
- No regression vs #402, #403/#414, #404 fixes.
