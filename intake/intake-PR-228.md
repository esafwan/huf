# Intake Dossier — PR #228

- **PR**: [#228 — "Refactor agent form UX: add section rail layout and Memory placeholder"](https://github.com/tridz-dev/huf/pull/228)
- **State**: OPEN · author `esafwan` · no comments, no reviews
- **Head**: `codex/implement-ux-updates-for-form` (tip `dc69965`, 1 commit)
- **Base**: `claude/refactor-agent-form-6rnVn` (**not** `develop`)
- **Size**: +347 / −191 across 5 files, frontend only
- **CI**: 3 failing checks — Frappe Linter, Server, Vulnerable Dependency Check
- **Intake date**: 2026-07-20

---

## 1. Current purpose and implementation

The PR is a frontend UX refactor of the Agent form, with two goals:

1. **Introduce a reusable "section rail" layout** for agent form tabs so tabs compose from smaller sections instead of growing into god-components:
   - New `SectionRailLayout` + `SectionBlock` components (`frontend/src/components/agent/form-base/SectionRailLayout.tsx`) rendering a left-side sticky rail (lg screens only) with per-section status dots (`empty`/`partial`/`complete`/`coming_soon`), meta text, and smooth-scroll anchor navigation.
   - `GeneralTab` refactored onto the rail, split into **Identity / Model / Instructions** sections. Description field moves out of an Accordion into the Identity section as a single-line `Input`; temperature/top_p values move from the label into an outline `Badge`.
   - `BehaviorTab` refactored onto the rail, split into **Chat Access / History / Execution** sections. Cross-field logic (allow_chat ⇄ persist_conversation ⇄ enable_multi_run guards and toasts) is preserved verbatim; some `FormDescription` copy is shortened.
2. **Add a disabled "Memory" tab placeholder** (`MemoryTab.tsx`, marked "Coming Soon", all inputs disabled) wired into `AgentFormPage` as a 5th tab (`grid-cols-4` → `grid-cols-5`, `fields: []`).

Behavior-preserving intent is explicit in the PR body; no backend, schema, or API changes.

## 2. Relevance

- **The idea is still relevant**: develop's agent form is large and keeps accreting tabs (now 7). A composable section layout is a reasonable direction, and the RFC for it exists as PR #156 (OPEN, `docs: Add RFC for schema-driven agent form refactoring`) — which is this PR's own base branch.
- **The code is not relevant as-is**: the PR predates ~918 commits of develop. Develop has since added Knowledge, Permissions, and Advanced Settings tabs, a scroll-layout `TabsList`, a HUF design-token restyle, orchestration default-plan editing in `BehaviorTab`, unsaved-changes guards, and numerous field additions. The PR's 4-tab → 5-tab assumption and Card-based markup no longer match the form it would land on.
- **The Memory placeholder is premature**: the actual memory features are still open as PR #282 (Scoped Memory Architecture) and PR #284 (Policy-Based Memory Storage). Shipping a dead placeholder tab ahead of the real feature adds UI surface with no backend contract to anchor it.

## 3. Diff and affected modules

| File | Change | Module |
|---|---|---|
| `frontend/src/components/agent/form-base/SectionRailLayout.tsx` | **New** (89 LOC): `SectionRailLayout`, `SectionBlock`, `RailSection`/`SectionStatus` types | Agent form UI (frontend) |
| `frontend/src/components/agent/GeneralTab.tsx` | Refactor to rail layout; Identity/Model/Instructions split; description Accordion → Input; slider values → Badge | Agent form UI |
| `frontend/src/components/agent/BehaviorTab.tsx` | Refactor to rail layout; Chat Access/History/Execution split; logic preserved; copy shortened | Agent form UI |
| `frontend/src/components/agent/MemoryTab.tsx` | **New** (43 LOC): static "Coming Soon" card, disabled inputs | Agent form UI |
| `frontend/src/pages/AgentFormPage.tsx` | Adds `memory` tab config entry, `grid-cols-5`, `<TabsContent value="memory">`; incidental lint fix `([_, config])` → `([, config])` | Agent form page |

No backend (`huf/`) files touched. No type/schema changes (`components/agent/types.ts` untouched).

## 4. Relationship to develop

- **Merge base**: `8105bdb` (Merge PR #134). Develop is **918 commits ahead** of that base.
- The PR's base branch `claude/refactor-agent-form-6rnVn` is itself only one docs commit (`b49b23c`, the RFC) on top of the same stale merge base; it exists solely as PR #156 (open docs RFC) and has never advanced toward develop.
- `git merge-tree --write-tree origin/develop origin/codex/implement-ux-updates-for-form` reports **content conflicts in all three modified files**:
  - `frontend/src/components/agent/BehaviorTab.tsx` — CONFLICT
  - `frontend/src/components/agent/GeneralTab.tsx` — CONFLICT
  - `frontend/src/pages/AgentFormPage.tsx` — CONFLICT
- Divergence scale since the merge base: BehaviorTab ±322 lines, GeneralTab ±302 lines, AgentFormPage +1167/−~. Develop's `AgentFormPage` now defines 7 tabs with a scroll `TabsList`; develop's `BehaviorTab` additionally contains orchestration default-plan editing (`DefaultPlanTable`); a HUF design-token sweep (`26fb6c9`) restyled the very Card/muted/rounded classes the PR still uses.
- The PR's new files (`form-base/SectionRailLayout.tsx`, `MemoryTab.tsx`) do not exist on develop and would apply cleanly — the conflicts are only in the refactored existing files.

## 5. Conflicts and overlapping PRs

**Direct conflicts (same files, open):**

| PR | Overlap | Notes |
|---|---|---|
| #362 `feat: queue-first agent runs` (head `feature/queue-first-agent-runs`, base develop) | `GeneralTab.tsx`, `AgentFormPage.tsx` (+ types.ts, chat stack) | Large open feature; whichever lands second rebases. |
| #403 `refactor(audio): canonical audio service` | `AgentFormPage.tsx` | Open. |
| #414 `refactor(audio): canonical audio service (PR #403 rebased…)` | `AgentFormPage.tsx` | Rebase-successor of #403; likely supersedes it. |
| #301 `feat(skills): add reusable Skills system` | `AgentFormPage.tsx` (adds SkillsTab) | Also adds a tab — same `tabConfig` region this PR edits. |
| #156 `docs: RFC for schema-driven agent form refactoring` | conceptual | PR #228's own base branch; still open. |

**Related (Memory feature, no file overlap):**

- #282 `feat(memory): Scoped Memory Architecture` — backend/agent.json memory work.
- #284 `feat: Policy-Based Memory Storage, Retrieval, and Chat Integration` — adds a real `MemoryPage`/memory components.

**GitHub mergeable status** is `MERGEABLE`, but only against its own stale base branch — not against develop (see §4).

## 6. Remaining work (to make the PR landable)

1. Decide fate of base branch: merge/close PR #156 or retarget #228 to `develop` (recommended).
2. Rebase/rewrite onto current develop: re-apply the section-rail idea to the 7-tab form, the scroll `TabsList`, HUF design tokens, and the new BehaviorTab orchestration section. This is effectively a re-implementation, not a conflict resolution.
3. Reconcile with PRs #362/#403/#414/#301 touching `AgentFormPage.tsx` (sequencing or coordination).
4. Fix the pre-existing `TriggerModal.tsx` typecheck error (noted in PR body as blocking `npm run typecheck`) or land it separately first.
5. Get CI green: Frappe Linter, Server, Vulnerable Dependency Check all fail on the PR (likely stale-base artifacts, but must be re-verified after retarget).
6. Decide whether the Memory placeholder ships at all, or waits for #282/#284 to define the real tab.
7. Add the rail layout to the remaining tabs (Triggers, Tools & MCP, Knowledge, Permissions, Advanced) or explicitly scope it to General/Behavior only.

## 7. Risks

- **Stale-branch risk (high)**: 918-commit drift; a naive merge or rebase will produce semantic breakage even where git auto-resolves (tab config shape, TabsList API, design tokens).
- **Behavior-regression risk (medium)**: the refactor restructures form layout; description field changes from Textarea-in-Accordion to a single-line Input (data-compatible but UX-visible), and rail status logic (`form.watch` on every render) adds render subscriptions to a large form.
- **Placeholder-debt risk (medium)**: the Memory tab is a dead UI surface whose contract may not match whatever #282/#284 eventually land; merging it early creates a second thing to undo.
- **Stacking risk (medium)**: the PR is stacked on an unmerged docs-only RFC branch; it cannot land independently without retargeting.
- **CI signal absent**: all checks fail; no reviewer has looked at it (0 comments, 0 reviews).
- **Coordination risk (low-medium)**: four other open PRs edit `AgentFormPage.tsx`; last-one-in pays the rebase.

## 8. Required tests

The PR itself reports only ESLint on touched files; typecheck fails on a pre-existing `TriggerModal.tsx` error. Before any merge:

- `npm run typecheck` clean (after fixing or isolating the TriggerModal error).
- `npx eslint` on the touched files; full `npm run build` to satisfy the repo's strict-TS rules (AGENTS.md: unused imports/vars fail the build — e.g. removed Card/Accordion imports must be fully swept).
- Frontend e2e (`frontend/e2e/`) covering the agent form: create agent, edit + save existing agent, tab navigation (all 7 tabs on develop), unsaved-changes guard interaction with the new rail layout.
- Manual/visual verification: rail hidden below `lg` breakpoint; anchor scroll targets (`agent-section-*` ids) don't collide across tabs; status dots update correctly (empty/partial/complete).
- Behavior logic regression check: allow_chat/persist_conversation/enable_multi_run guard toasts still fire (logic is carried over verbatim, but verify after rewrite onto develop).
- CI green: Frappe Linter, Server, Vulnerable Dependency Check.

## 9. Recommended disposition

**Close-and-reimplement (do not merge, do not attempt a straight rebase).**

The design idea (composable section-rail form layout) is worth keeping and has an open RFC (#156). The implementation is unsalvageable as a diff: it targets a 918-commits-stale base, conflicts in every modified file, restyles components the design-token sweep has since rewritten, and assumes a 4-tab form that no longer exists. The Memory placeholder should be dropped from any rewrite until #282/#284 settle the memory UI contract.

Concretely: close #228 (and decide #156: merge the RFC as docs or close), then schedule a fresh "agent form section-rail layout (v2)" task against current develop, sequenced after #362 and #403/#414 land to avoid a three-way `AgentFormPage.tsx` collision.

## 10. Atomic subtasks (for the reimplementation)

| # | Subtask | Difficulty | Risk | Uncertainty |
|---|---|---|---|---|
| 1 | Close/retarget housekeeping: close #228, resolve #156 (merge RFC or close), open replacement issue | Trivial | Low | Low |
| 2 | Port `SectionRailLayout`/`SectionBlock` to develop, restyled with current HUF design tokens | Low | Low | Low |
| 3 | Refactor `GeneralTab` onto rail, preserving current develop fields (prompt selection, max_context_chars, etc.) | Medium | Medium | Medium |
| 4 | Refactor `BehaviorTab` onto rail, preserving develop's orchestration `DefaultPlanTable` section and guard logic | Medium | Medium | Low |
| 5 | Wire rail into `AgentFormPage` against the 7-tab scroll `TabsList`; coordinate with #362/#403/#414/#301 sequencing | Medium | High | High |
| 6 | Fix pre-existing `TriggerModal.tsx` typecheck error (separate small PR) | Low | Low | Low |
| 7 | (Deferred) Real Memory tab once #282/#284 land — replaces the placeholder concept | Medium | Medium | High |
| 8 | e2e + typecheck + eslint + build validation; CI green | Low | Low | Low |

## 11. Acceptance criteria (for the reimplementation track)

- `SectionRailLayout`/`SectionBlock` exist under `frontend/src/components/agent/form-base/`, styled with current design tokens, reused by at least General and Behavior tabs.
- All 7 develop tabs render and navigate correctly; rail is hidden below the `lg` breakpoint; no duplicate `agent-section-*` ids across tabs.
- No behavior regressions: provider/model filtering, sliders, instructions textarea, chat/persist/multi-run guards, orchestration plan editing, unsaved-changes guard all work as on develop.
- `npm run typecheck`, `npx eslint`, and `npm run build` pass; frontend e2e agent-form suite passes.
- No placeholder/dead Memory tab ships unless the memory feature's UI contract is merged.
- All GitHub checks green on the replacement PR.
