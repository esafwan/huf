# Intake Dossier — PR #340

**Title:** Security: enforce route-level capability gating (audit findings 1.5–1.8, 5.1–5.3, 2.6)
**Author:** esafwan · **State:** OPEN · **Created:** 2026-07-04 · **Last updated:** 2026-07-07
**Head:** `fix/route-capability-gating` → **Base:** `feature/huf-design-system` (stale base — see §4)
**Size:** +74 / −24 across 8 files (6 frontend source files + 2 binary screenshots)
**GitHub mergeable:** CONFLICTING

---

## 1. Current purpose and implementation

The PR fixes the critical finding from a frontend UX/capability audit (`MoreFix.md` §5.1, refined in `MoreFix_Pass2.md` §1): authorization in the HUF React dashboard was enforced **only as sidebar visibility**. Any authenticated user who guessed an admin URL (`/users`, `/roles`, `/mcp`, `/providers`, `/integrations`, `/models`) could open and use the page; the UI never blocked the route itself.

Implementation, in two parts:

**Route-level gating (finding 5.1)**
- `frontend/src/components/ProtectedRoute.tsx`: gains an optional `capability` prop. When set, it waits for `usePermissions()` to load, then renders an on-brand "Access Denied" card (shadcn `Card`/`Button`, `ShieldAlert` icon, semantic tokens, link back to Dashboard) instead of the page when `hasCapability()` fails. Without the prop, behavior is unchanged (auth-only) — fully backward compatible.
- `frontend/src/App.tsx`: applies the prop to 8 route definitions:
  - `/users` → `users.manage`
  - `/roles` → `roles.manage` (previously completely ungated — highest-risk finding)
  - `/mcp`, `/mcp/:mcpId` → `system.mcp.manage`
  - `/providers` → `system.providers.manage`
  - `/integrations`, `/integrations/:settingId` → `system.integrations.manage`
  - `/models` → `system.models.manage`
- Broad-access routes (Dashboard, Agents, Chat, Executions, Flows, Data, Knowledge) deliberately left ungated.

**Sidebar / action gating corrections (findings 1.5, 1.7, 1.8, 5.2, 5.3)**
- `frontend/src/components/app-sidebar.tsx`:
  - Models item: `system.providers.manage` → `system.models.manage` (1.7)
  - Knowledge item: `agent.use` → `knowledge.use` (1.5)
  - Agent Prompts / Agent Summary Prompts items: `agent.use` → `agent.edit` (1.8); Agent Prompts gets a distinct `FileText` icon instead of sharing `ScrollText` (1.3)
- `frontend/src/pages/AgentsPage.tsx`: "Configure" action and card onClick gated to `agent.edit` (5.2).
- `frontend/src/components/UsersHeaderActions.tsx`: "View Role details" button renders only with `roles.manage` (5.3).
- `frontend/src/pages/DataTableBuilderPage.tsx`: dead ternary `isLayout ? '' : ''` simplified to `''` (2.6).
- `docs/pr-screenshots/`: two binary PNGs (access-denied proof, admin full-access proof).

Explicitly deferred by the author: finding 1.6 (Data page needs a dedicated `data.*` capability that does not yet exist in the backend catalogue) — see §6.

## 2. Is the PR still relevant?

**Yes — the vulnerability it fixes is still live on `develop`.**

- `origin/develop:frontend/src/components/ProtectedRoute.tsx` is still the ungated auth-only version (no `capability` prop, no `usePermissions`).
- `origin/develop:frontend/src/components/app-sidebar.tsx` still carries the wrong capabilities the audit flagged: Models is `system.providers.manage` (line 121), Knowledge is `agent.use`, Agent Prompts is `agent.use`.
- No other open PR touches `frontend/src/components/ProtectedRoute.tsx` — PR #340 is the **only** open fix for route-level gating.

All capabilities referenced by the PR exist in the backend catalogue on develop (`huf/permissions.py` lines 32–62: `agent.edit`, `knowledge.use`, `system.models.manage`, `users.manage`, `roles.manage`, `system.mcp.manage`, `system.integrations.manage`, `system.providers.manage`), so the fix is purely frontend and needs no backend change.

## 3. Current diff and affected modules

4 commits on head not in develop:

| Commit | Subject |
| :----- | :------ |
| `e8e6651` | security: enforce route-level capability gating |
| `41e4b6a` | Fix additional sidebar capability mismatches and dead ternary |
| `658dcb3` | Add validation screenshots (admin full access + access-denied gate) |
| `82f120d` | Guard agent card click, name the missing capability in access-denied |

Files changed (all under `frontend/` + docs):

| File | +/- | Module |
| :--- | :-- | :----- |
| `frontend/src/components/ProtectedRoute.tsx` | +40/−3 | Frontend routing/auth |
| `frontend/src/App.tsx` | +8/−8 | Frontend routing (8 route defs) |
| `frontend/src/components/app-sidebar.tsx` | +6/−6 | Frontend navigation |
| `frontend/src/components/UsersHeaderActions.tsx` | +7/−0 | Frontend users page |
| `frontend/src/pages/AgentsPage.tsx` | +12/−6 | Frontend agents page |
| `frontend/src/pages/DataTableBuilderPage.tsx` | +1/−1 | Frontend data-table builder |
| `docs/pr-screenshots/security-access-denied.png` | binary | Docs |
| `docs/pr-screenshots/security-admin-full-access.png` | binary | Docs |

No backend (Python) changes, no DocType schema changes, no hooks.

## 4. Relationship to `develop` / target branch

- The PR's base, `feature/huf-design-system`, is **already merged into `develop`** (`git merge-base --is-ancestor` confirms). The base should be **retargeted to `develop`**; keeping the merged design-system branch as base only adds noise.
- The head was branched from the design-system line (merge-base with develop: `f9a11a5 "Add PR1 validation screenshots"`). Since that line is now in develop, a rebase onto `origin/develop` is mechanically straightforward except for one file (see §5).
- `git merge-tree` of head → develop: `App.tsx`, `AgentsPage.tsx`, `DataTableBuilderPage.tsx` all auto-merge cleanly. Only `app-sidebar.tsx` conflicts.

## 5. Conflicts, dependencies, and overlapping PRs

**Conflict (the only one): `frontend/src/components/app-sidebar.tsx`.**

The design-system merge restructured the sidebar on develop after this PR branched:
- Imports changed (`NavLink` added, new icons `Boxes, Terminal, Settings, ChevronRight, Shield`, collapsible nav primitives).
- Nav items were reordered and new items added: Artifacts, Console, Integration Services; Agent Summary Prompts moved into the admin section.
- The PR's hunks (icon import line, Agent Prompts/Summary Prompts entries, Models capability) land exactly on the restructured regions → 3 content conflicts.

Resolution is a **re-application, not a textual merge**: the four capability/icon fixes must be re-applied by hand onto develop's new sidebar structure. Small in scope (6 changed lines of intent) but requires care because the surrounding structure changed.

**Overlapping open PRs (same files):**

| PR | Overlap | Nature |
| :-- | :------ | :----- |
| **#346** `fix/data-permissions` — "granular capability model for Data feature permissions" | `app-sidebar.tsx`, `DataTableBuilderPage.tsx` | **Complementary / dependent.** It introduces the `data.tables.manage` capability — i.e. it implements finding 1.6, which PR #340 explicitly deferred. Does not touch the same lines as #340 in either file, but both edit the sidebar → whoever merges second re-resolves. Recommend landing #340 first, then #346 adds its items onto the gated sidebar. |
| **#283** `feat/sidebar-two-level-nav` | `app-sidebar.tsx` | **High collision risk.** Reorganizes the sidebar navigation structure; would invalidate #340's conflict resolution if it lands first (and vice versa). Sequencing decision needed. |
| #301 `feature/skills-system`, #284 `feat/knowledge-memory-merge`, #193 `feat/app-agent-discovery-implementation`, #175 `feature/flow-backend-integration` | `App.tsx` + `app-sidebar.tsx` | Add new routes/sidebar items; each landing before #340 grows the conflict surface in `app-sidebar.tsx`. |
| #362 `feature/queue-first-agent-runs`, #260 `feat_chat_ui`, #243 `feat/design-simplified-hub-homepage-interface` | `App.tsx` only | Auto-mergeable today; only relevant if they restructure existing route blocks. |

**Dependencies:** none technical (all capabilities already exist on develop). Logical dependency relationship: #346 completes what #340 defers (finding 1.6).

## 6. Findings already addressed elsewhere

- **Finding 1.6 (Data page capability)** — deliberately out of scope here; addressed by open PR #346 (`data.tables.manage` + page-level guard in `DataTableBuilderPage.tsx`). Do not duplicate in this PR.
- No other audit finding claimed by #340 (1.5, 1.7, 1.8, 5.1–5.3, 2.6) is addressed by any other open PR.

## 7. Remaining work

1. Retarget base to `develop` and rebase onto `origin/develop` (new owned branch per orchestrator policy).
2. Resolve the `app-sidebar.tsx` conflict by re-applying the four sidebar fixes onto develop's restructured nav.
3. Re-verify the gated-route list against develop's current `App.tsx` — develop now has routes/items the PR predates (Console, Artifacts, Integration Services, Skills pending in #301); decide whether any new admin route also needs a `capability` prop (at minimum, audit; don't expand scope silently).
4. Re-run build/lint and re-capture the access-denied verification on the rebased branch.
5. Sequence against #346 and #283 (see §5).

## 8. Frappe-standard concerns

- Pure React frontend change; no Python, no DocType JSON, no migrations, no fixtures.
- Screenshots committed as binaries into `docs/pr-screenshots/` — acceptable per repo convention (other PRs do the same), but they bloat the repo; consider whether they belong in the PR body instead. Low priority.
- Must respect the repo's strict TypeScript build (`tsc -b`): unused imports/vars fail the build — relevant when re-resolving the sidebar imports.
- Uses existing shadcn/ui components and semantic color tokens — consistent with the design-system conventions now on develop.

## 9. Security, migration, compatibility, and regression risks

- **Security posture:** this is UX-layer gating only. Backend API endpoints remain the real authorization boundary (`huf/permissions.py`, `has_capability`). The PR raises the bar against casual URL guessing but must not be mistaken for server-side enforcement. Worth stating in review/merge notes.
- **Regression risk (lockout):** a wrong capability string on a route renders the page inaccessible even to intended admins until fixed. All strings were cross-checked against `huf/permissions.py` on develop and are valid. The `Huf Admin` role receives all capabilities, so Administrator is unaffected.
- **Regression risk (UX):** gating Agents-page card onClick to `agent.edit` changes click behavior for `Huf User`/`Huf Viewer` roles (card no longer navigates); intentional, but should be called out in release notes.
- **Compatibility:** the `capability` prop is optional — existing ungated `ProtectedRoute` usages are untouched. Zero breaking change to other routes.
- **Merge risk:** `app-sidebar.tsx` conflict plus up to 5 other open PRs editing the same file — conflict surface grows over time; land soon.
- **Migration risk:** none.

## 10. Required tests

- `cd frontend && npx tsc -b && npx vite build` — must pass (author reports passing pre-rebase; must re-verify post-rebase).
- `cd frontend && npx eslint` on changed files — clean (3 pre-existing `no-explicit-any` errors elsewhere are out of scope).
- Manual live verification (per author's original test plan, to be repeated on the rebased branch):
  - Administrator (full capabilities) retains access to all gated routes.
  - Simulated zero-capability session gets the Access Denied screen on `/models`, `/users`, `/roles`, `/mcp`, `/providers`, `/integrations`.
  - Sidebar shows distinct icons for Agent Prompts vs Agent Summary Prompts; Knowledge/Models items hidden for users without the corrected capabilities.
- No automated test suite exists for the frontend routing layer; none required by repo convention.

## 11. Recommended disposition

**Repair — rebase through a new owned branch onto `develop`, retarget the PR, then Continue.**

Rationale: the fix is still needed, small, correct, and the only open PR addressing route-level gating. The only blocker is the stale base and the single-file sidebar conflict, which is a bounded manual re-application. Do **not** Close or Replace — the security finding is real and unaddressed elsewhere. Do not merge as-is — CONFLICTING and based on an already-merged branch.

## 12. Phases and atomic subtasks

**Phase A — Rebase & conflict repair**
- **A1.** Create owned branch from `origin/develop`; cherry-pick/rebase the 4 head commits (`e8e6651`, `41e4b6a`, `658dcb3`, `82f120d`); retarget PR base to `develop`.
  - Difficulty: easy · Risk: low · Uncertainty: low · Type: git/mechanical
- **A2.** Resolve `app-sidebar.tsx` conflict: re-apply the 4 sidebar fixes (Models → `system.models.manage`; Knowledge → `knowledge.use`; Prompts/Summary Prompts → `agent.edit`; `FileText` icon for Agent Prompts) onto develop's restructured nav, preserving new items (Artifacts, Console, Integration Services) and mixed indentation style.
  - Difficulty: medium · Risk: medium (wrong capability string = lockout) · Uncertainty: low · Type: code-edit
- **A3.** Route audit: diff gated-route list in `App.tsx` against develop's current routes (Console, Artifacts, Integration Services, pending Skills route from #301); document whether new admin routes need `capability` props; add only if clearly the same class of admin page.
  - Difficulty: easy · Risk: low · Uncertainty: **medium** (judgment call on scope) · Type: analysis + optional code-edit

**Phase B — Verification**
- **B1.** `tsc -b && vite build` + ESLint on changed files.
  - Difficulty: easy · Risk: low · Uncertainty: low · Type: build/test
- **B2.** Live RBAC verification (admin full access + zero-capability access-denied on all 8 gated routes) with fresh screenshots.
  - Difficulty: medium · Risk: low · Uncertainty: low · Type: manual QA (needs running huf.localhost environment)

**Phase C — Sequencing & landing**
- **C1.** Coordinate merge order with #346 (complementary; lands after, adds `data.tables.manage`) and #283 (sidebar restructure; whichever lands second owns the next conflict).
  - Difficulty: easy · Risk: low · Uncertainty: medium (external timing) · Type: coordination

## 13. Dependency graph

```
A1 (rebase/retarget)
 └─ A2 (sidebar conflict resolution)        ─┐
 └─ A3 (route audit — parallel with A2)     ─┴─ B1 (build/lint) ── B2 (live RBAC QA) ── C1 (sequenced merge with #346/#283)
```

A2 and A3 are independent and may run in parallel (different files: `app-sidebar.tsx` vs `App.tsx`). B1/B2 require both. C1 is a merge-train decision, not code.

## 14. Acceptance criteria (for the repair work)

1. PR base retargeted to `develop`; head rebased; GitHub reports mergeable (no conflicts).
2. `frontend/src/components/app-sidebar.tsx` on the rebased branch contains develop's full restructured nav **plus** the four capability/icon fixes; no new nav items lost.
3. All 8 routes in `App.tsx` carry the correct `capability` props matching `huf/permissions.py` strings.
4. `tsc -b && vite build` passes; ESLint clean on changed files.
5. Live check: zero-capability user sees Access Denied on gated admin routes; Administrator unaffected.
6. No scope creep: finding 1.6 stays with PR #346; backend catalogue untouched.
