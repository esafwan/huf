# Intake Dossier — PR #156

- **PR**: #156 — "docs: Add RFC for schema-driven agent form refactoring"
- **Author**: esafwan
- **State**: OPEN · **Base**: `develop` · **Head**: `claude/refactor-agent-form-6rnVn`
- **Created/Updated**: 2026-02-20 (single commit `b49b23c`, no updates since)
- **Size**: +707 / −0 across 1 file
- **GitHub mergeable**: MERGEABLE
- **Dossier date**: 2026-07-20 (analysis against `origin/develop` @ `95daa90`)

---

## 1. Current Purpose / Implementation

PR #156 is a **documentation-only PR**. It adds one new file, `docs/rfcs/agent-form-refactor.md` (707 lines): an RFC proposing a schema-driven refactoring of the React agent form. No runtime code is changed.

The RFC contains:

- **Current-state analysis** of the agent form: an 896-line "god component" `AgentFormPage.tsx` with 24 `useState` hooks, 6 `useEffect`s, 12+ handlers, plus ~1,740 lines across 11 child components (`GeneralTab`, `BehaviorTab`, `TriggersTab`, `ToolsTab`, `AgentHeader`, `InstructionsTextarea`, `TriggerModal`, `TriggerFieldsConfig`, `TriggerFieldsRenderer`, `types.ts`, `formValidation.ts`).
- **Problem catalogue**: god component anti-pattern, Frappe `0/1 ↔ boolean` conversion duplicated in 3 places, decoupled schema/UI/layout definitions, missing i18n, prop drilling, and cross-field validation rules buried in JSX event handlers.
- **Comparative study** of schema-driven forms in Frappe, Strapi, n8n, Directus, RJSF, and Formily.
- **Five-phase refactor plan**: (1) extract custom hooks, (2) single `FieldDefinition[]` schema config, (3) generic field renderer, (4) `react-i18next` integration, (5) centralize Frappe↔form transformations. Recommended order: 1 → 5 → 2 → 3 → 4.
- **Migration strategy** table (effort/risk/behavior-change per phase) and a before/after example: adding a field drops from 4+ files / ~30 lines to 2 files / ~8 lines.
- Acknowledges what already works: `TriggerFieldsConfig` is already schema-driven, Zod + React Hook Form are sound, hidden-tab error detection is good UX.

## 2. Relevance

- **The problem is real and has worsened.** The RFC's diagnosis is confirmed and amplified by current `develop`: `frontend/src/pages/AgentFormPage.tsx` is now **1,889 lines with 48 `useState` hooks** (vs 896 / 24 when the RFC was written). The `components/agent/` directory has grown from ~11 to 19 files (new: `AdvancedTab`, `KnowledgeTab`, `PermissionsTab`, `AgentKnowledgeModal`, `DeleteAgentDialog`, `FormSettingsSection`, `PromptTemplateSection`, `TriggerDocEventExtras`, `DefaultPlanTable`). The scalability concern the RFC raises is more pressing now than in February.
- **The analysis section is stale.** §2 "Current Implementation" (file map, line counts, Zod schema of 12 flat fields) describes the form as of 2026-02-20 and no longer matches the code. Anyone executing the plan must re-derive the current state; the RFC's phase structure remains valid as a direction, not as a literal specification.
- **No code depends on this PR.** Being docs-only, merging or closing it has zero build/runtime impact. Its value is purely as an agreed architectural direction.
- The repo currently has **no `docs/` directory on `develop`**, so this PR also introduces a new top-level docs location — a (minor) convention decision.

## 3. Diff and Affected Modules

- Diff: one new file, `docs/rfcs/agent-form-refactor.md`, +707 lines, mode 100644. No deletions, no modifications.
- **Affected modules: none at runtime.** The file is Markdown documentation.
- Modules *discussed* by the document (not touched): `frontend/src/pages/AgentFormPage.tsx`, `frontend/src/components/agent/*`, `frontend/src/utils/formValidation.ts`, `frontend/src/types/agent.types.ts` (referenced), and a proposed new `frontend/src/lib/form-schema` + `hooks/` structure.
- Repo-side note: the RFC file itself renders cleanly (well-formed Markdown, internal code fences balanced).

## 4. Relationship to develop

- Merge-base: `8105bdb` (2026-02-20). The PR branch is **918 commits behind** `origin/develop` and 1 commit ahead (`b49b23c`).
- Because the PR only *adds* a path that does not exist on `develop` (`docs/` is absent on develop), there is no content overlap; GitHub reports MERGEABLE and a rebase would be trivial (single commit, no conflicting hunks).
- The branch has not been updated since creation; its staleness is informational only (the stale "current implementation" analysis described in §2).

## 5. Conflicts and Overlapping PRs

- **File-level conflicts: none.** No other open PR touches `docs/rfcs/agent-form-refactor.md`; the path doesn't exist on `develop`.
- **PR #228** ("Refactor agent form UX: add section rail layout and Memory placeholder", `codex/implement-ux-updates-for-form`) is **stacked on this PR's branch** (its base is `claude/refactor-agent-form-6rnVn`) and modifies `AgentFormPage.tsx`, `GeneralTab.tsx`, `BehaviorTab.tsx`, plus adds `form-base/SectionRailLayout.tsx` and `MemoryTab.tsx`. No file conflict with #156, but it is a *dependent*: merging/closing/rewriting #156's branch affects #228's base. It also represents a **competing/overlapping direction** — #228 does ad-hoc UX surgery on the same files the RFC proposes to restructure wholesale.
- **Other open PRs touching the same frontend surface** (`AgentFormPage.tsx` / `components/agent/*`): #175 (flow backend integration), #301 (skills system), #358 (Python code execution), #360 (SSH tool execution), #362 (queue-first agent runs), #403/#414 (audio service refactor). None conflict with the doc file, but each adds fields/tabs to the form — meaning the god-component problem grows and any future RFC implementation will need to absorb their additions.

## 6. Remaining Work

- RFC accuracy pass: refresh §2/§3 line counts, file map, and Zod schema to match current `develop` (or add an explicit "as of 2026-02-20" caveat).
- Decision needed from maintainers: adopt, adopt-with-amendments, or reject the RFC. The document is marked **Status: Proposal** with no recorded review outcome.
- If adopted: reconcile with PR #228 (stacked on this branch, overlapping direction) and sequence against in-flight PRs (#175/#301/#358/#360/#362/#403/#414) that keep enlarging the form.
- If merged: nothing further — it is a doc. Implementation of Phases 1–5 would be separate PRs.

## 7. Risks

- **Staleness risk (medium)**: the RFC's "current implementation" section misleads anyone who treats it as up-to-date; the form has ~2× the lines and hooks it documents.
- **Coordination risk (medium)**: merging signals architectural direction; PR #228 and the other form-touching PRs may conflict with that direction, causing rework either way.
- **Branch-stack risk (low)**: #228's base is this branch; closing or force-updating #156 strands it.
- **Convention risk (low)**: introduces a new top-level `docs/` tree; there is no existing home for RFCs on `develop` to slot into.
- **Zero technical risk** to build, tests, or runtime from the diff itself.

## 8. Required Tests

- None applicable to the diff (docs-only; no code, no config, no CI impact).
- Verification performed for this dossier: file list/diff inspection via `gh pr diff 156`, merge-base and ahead/behind counts vs `origin/develop`, `git ls-tree` confirming `docs/` absent on develop, overlap scan of open PRs touching `docs/rfcs`, `AgentFormPage`, or `components/agent`.
- If merged, no test run is required; if the RFC is later *implemented*, the frontend build (`frontend/`, strict TS — unused-symbol failures per AGENTS.md) and form-level e2e coverage become the gate.

## 9. Recommended Disposition

**Merge after a light refresh (or merge as-is with a staleness note), then decide on adoption explicitly.**

The document is a useful, well-structured architectural analysis of a problem that has measurably worsened since it was written (896→1,889 lines, 24→48 `useState`). There is no merge risk. The only real decision is whether the schema-driven direction is endorsed — that should be a maintainer call, ideally made together with the disposition of stacked PR #228. Closing without a recorded decision would waste the analysis; merging unreviewed without an adoption decision is harmless but inert.

## 10. Atomic Subtasks

| # | Subtask | Difficulty | Risk | Uncertainty |
|---|---------|-----------|------|-------------|
| 1 | Rebase/verify branch against `develop` (trivial; new path only) | Trivial | None | None |
| 2 | Refresh RFC §2/§3 to current code (or stamp "as of 2026-02-20" caveat) | Small | None | Low — needs one pass over current `AgentFormPage.tsx`/`components/agent/` |
| 3 | Maintainer review: adopt / amend / reject the schema-driven direction | Small (decision, not code) | Directional | **High** — no review outcome recorded; stacked #228 complicates |
| 4 | Resolve relationship with PR #228 (merge order, rebase #228, or supersede) | Small | Low | Medium — depends on subtask 3 |
| 5 | Merge PR #156 (docs only) | Trivial | None | None |
| 6 | (If adopted) Phase 1: extract hooks from `AgentFormPage` | Medium | Low | Medium — must absorb fields added by #175/#301/#358/#360/#362/#403/#414 |
| 7 | (If adopted) Phase 5: centralize Frappe↔form boolean transforms | Small | Low | Low |
| 8 | (If adopted) Phases 2–3: field schema + generic renderer | Large | Medium | High — touches every tab; needs re-analysis of current form |
| 9 | (If adopted) Phase 4: `react-i18next` integration | Medium | Low | Medium — new dependency; check bundle/policy |

Subtasks 6–9 are out of scope for PR #156 itself; they are the follow-on work the RFC proposes.

## 11. Acceptance Criteria

- `docs/rfcs/agent-form-refactor.md` is present on `develop` after merge, identical in content to commit `b49b23c` (plus any staleness-caveat edits from subtask 2).
- No other file in the repo is modified by the merge.
- A maintainer decision on the RFC's Status (Proposal → Accepted / Rejected / Superseded) is recorded (in the doc header or PR thread), including the disposition of stacked PR #228.
- No CI/build/test regressions (expected: none, docs-only).
