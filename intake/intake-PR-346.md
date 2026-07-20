# Intake Dossier — PR #346

**Title:** feat: Add granular capability model for Data feature permissions
**Author:** esafwan · **State:** OPEN · **Created:** 2026-07-04 · **Last updated:** 2026-07-13
**Head:** `fix/data-permissions` → **Base:** `develop` (correct target)
**Size:** +353 across 10 files (6 Python + 1 DocType JSON + 3 frontend TSX); 2 new files
**GitHub mergeable:** CONFLICTING (mergeStateStatus: DIRTY)
**Commits:** `c4d46f51` "Add granular capability model for Data feature permissions", `7298e572` "Harden data-table API: guard apply_data_permissions, validate table_name"

---

## 1. Current purpose and implementation

The PR resolves deferred audit finding 1.6 (see intake-PR-340.md): the Data feature has no capability model of its own. Two concrete defects on develop:

1. The sidebar "Data" item is gated behind `agent.view_all` — semantically wrong.
2. Every dynamically generated data-table DocType (`HF {table_name}`) is created with a single hardcoded `System Manager` permission row, so non-admins get a hard `PermissionError` on any record in any data table regardless of what the UI implies.

Implementation:

**New capabilities** (registered in `huf/permissions.py` `CAPABILITIES` + seeded into `DEFAULT_ROLE_CAPABILITIES`):
- `data.tables.manage` — create/edit/delete table schemas
- `data.records.create` — create records
- `data.records.view_own` / `data.records.view_all` — read own / all records
- `data.records.edit_own` / `data.records.edit_all` — edit + delete own / all records

Seed defaults: Huf Manager gets manage + create + view_all + edit_all; Huf User gets create + view_all + edit_own; Huf Viewer gets view_own; Huf Admin inherits everything via `list(CAPABILITIES.keys())`.

**Backend enforcement:**
- `huf/huf/doctype/huf_data_table/api.py`: `_require_data_manage()` guards `create_data_table` / `update_data_table` / `delete_data_table` / new `apply_data_permissions`; `_require_data_view()` guards `get_table_record_counts` / `get_table_schema`. Also adds a `table_name` regex validation (`[A-Za-z0-9][A-Za-z0-9 _-]{0,139}`) — hardening from commit `7298e572`.
- New `huf/huf/doctype/huf_data_table/permissions.py` (~200 lines): `sync_data_table_permissions()` rebuilds the `permissions` child table of every generated `HF *` DocType from each Huf Role's current `data.*` grants, using Frappe's **native `if_owner` mechanism** (one row per `(frappe_role, if_owner)` pair; System Manager full-access row always preserved; rows with no effective permission dropped). Failures per table are logged and skipped.
- `huf/huf/doctype/huf_role/huf_role.py`: `on_update` now calls `sync_data_table_permissions()` (wrapped in try/except + `log_error`) so capability edits take effect immediately.
- `huf/huf/doctype/huf_role_permission/huf_role_permission.json`: the 6 new capabilities added to the static `Select` options string (required — Frappe rejects unknown Select values before Python validation; the author caught this only via a real `bench migrate`).
- New migration patch `huf/patches/v1/sync_data_table_permissions.py` registered in `huf/patches.txt`; no-ops when the `Huf Data Table` registry table does not exist.

**Frontend:**
- `frontend/src/components/app-sidebar.tsx`: Data item now requires any of `data.tables.manage` / `data.records.view_own` / `data.records.view_all`; nav item type extended to allow `capability: string | string[] | null` with an any-of filter.
- `frontend/src/pages/DataTableBuilderPage.tsx`: access-denied card (Shield icon) for users without `data.tables.manage`.
- `frontend/src/pages/RolesPage.tsx`: new `data` category in `CATEGORY_ORDER`.

## 2. Is the PR still relevant?

**Yes — both defects are still live on `develop`, verified against the worktree at `origin/develop` (`95daa90`):**

- `frontend/src/components/app-sidebar.tsx:65` — Data item is still `capability: "agent.view_all"`.
- `huf/huf/doctype/huf_data_table/api.py:61-64` — generated DocTypes are still created with a single hardcoded `System Manager`-only permission row; no `has_capability` guards anywhere in the file.
- `huf/permissions.py` on develop has no `data.*` capabilities (catalogue ends at `roles.manage`).
- No other open PR implements data-table permissions; #340/#409 explicitly defer finding 1.6 to this PR.

## 3. Current diff and affected modules

| File | Change | Module |
| :--- | :----- | :----- |
| `huf/permissions.py` | +13 | Capability catalogue + role seed defaults |
| `huf/huf/doctype/huf_data_table/api.py` | +62/−1 | Data-table whitelisted API (guards, validation, sync hook, new endpoint) |
| `huf/huf/doctype/huf_data_table/permissions.py` | +200 (new) | Permission sync engine for generated DocTypes |
| `huf/huf/doctype/huf_role/huf_role.py` | +12 | `on_update` → permission sync |
| `huf/huf/doctype/huf_role_permission/huf_role_permission.json` | +1/−1 | Static Select options for `capability` |
| `huf/patches.txt` | +1/−1 | Patch registration |
| `huf/patches/v1/sync_data_table_permissions.py` | +22 (new) | Backfill patch |
| `frontend/src/components/app-sidebar.tsx` | +19/−4 | Sidebar gating |
| `frontend/src/pages/DataTableBuilderPage.tsx` | +17/−1 | Access-denied state |
| `frontend/src/pages/RolesPage.tsx` | +1 | Roles UI category |

Backend modules touched: capability/RBAC layer (`huf/permissions.py`), Huf Role lifecycle, dynamic data-table subsystem, migration patches. Frontend: navigation, data-table builder page, roles page. No changes to agent runtime, flows, knowledge, or MCP.

## 4. Relationship to `develop`

- Base is already `develop` — no retargeting needed.
- The head branched recently enough that its diff context still matches current develop for **8 of 10 files**: `api.py`, `permissions.py`, `huf_role.py`, `huf_role_permission.json`, `RolesPage.tsx`, `DataTableBuilderPage.tsx` regions, and both new files apply cleanly.
- Two files have moved on develop since the PR's base (see §5) → GitHub reports CONFLICTING.
- Note: develop commit `e03a5c7` (2026-03-07) already renamed the generated-DocType prefix `HT ` → `HF `; the PR is based after it and consistently uses `HF ` — no prefix drift.

## 5. Conflicts, dependencies, and overlapping PRs

**Conflict 1 (certain): `huf/patches.txt`.**
Both sides appended at EOF after `huf.patches.v1.repair_tool_call_messages`: the PR adds `huf.patches.v1.sync_data_table_permissions`; develop added `huf.patches.v1.fix_agent_message_status` (commit `3d63a15`, 2026-07-14 — one day after the PR's last update). Trivial resolution: keep both lines, PR's patch last.

**Conflict 2 (near-certain): `frontend/src/components/app-sidebar.tsx`.**
Develop restructured the sidebar after the PR branched (`9de768c`, `d41590e`): a `filterItemsByCapability` helper now exists (line 179), a second `settingsNavItems` list was added, new items (Artifacts, Console, Integration Services) appeared, and indentation is mixed. The PR's hunks target the old inline-filter structure and the old single-list layout, so at least the filter-logic hunk conflicts; the Data-item hunk may still apply (`capability: "agent.view_all"` still present at line 65) but must be re-checked. Resolution is a **re-application**: extend the new `filterItemsByCapability` helper to accept `string | string[]` and set the Data item's capability list — small intent, changed surroundings.

**Likely clean:** the other 8 files — verified that develop's current content matches the PR's diff context in every hunk region (`permissions.py` catalogue/seed regions, `huf_role.py` `on_update`, `huf_role_permission.json` options string, `api.py` imports/CRUD bodies, `RolesPage.tsx` `CATEGORY_ORDER`).

**Overlapping open PRs:**

| PR | Overlap | Nature |
| :-- | :------ | :----- |
| **#409** `task/PR-340-repair` (rebase of #340, route-level capability gating) | `app-sidebar.tsx`, `DataTableBuilderPage.tsx` | **Complementary, agreed boundary.** #409 explicitly states "Finding 1.6 (Data page capability) stays with #346 as agreed" and its sidebar fixes were re-applied by hand onto develop's restructured nav. In `DataTableBuilderPage.tsx` the two PRs touch different regions (#409: dead ternary ~lines 196/253; #346: imports + early return) — likely auto-merge. Sequencing: whichever lands second re-resolves `app-sidebar.tsx`; #346's resolution must preserve #409's corrected capabilities (Models → `system.models.manage`, Knowledge → `knowledge.use`, Prompts → `agent.edit`) if it lands second. |
| **#340** `fix/route-capability-gating` | same files | Superseded by #409; ignore except for history. |
| **#283** `feat/sidebar-two-level-nav` | `app-sidebar.tsx` | **High collision risk.** Restructures sidebar navigation; whichever of #346/#283 lands second owns a fresh sidebar conflict. Sequencing decision needed. |
| #301, #284, #193, #175 | `app-sidebar.tsx` (new nav items) | Grow the sidebar conflict surface over time; another reason to land soon. |

**Dependencies:** none technical — everything the PR needs (capability layer, `has_capability`, `HUF_ROLE_FRAPPE_ROLE_MAP`) exists on develop. Logical: this PR completes the piece #340 deferred (finding 1.6); #409's body already documents the agreed split.

## 6. Findings already addressed elsewhere

- Finding 1.6 is this PR's own scope; no other open PR implements it. #340/#409 cover the sibling findings (1.5, 1.7, 1.8, 5.1–5.3, 2.6) and deliberately exclude 1.6 — no duplication risk as long as the boundary is respected during rebase.
- The hardcoded `System Manager`-only permission row defect is not addressed anywhere else.

## 7. Remaining work

1. Rebase `fix/data-permissions` onto `origin/develop` via a new owned branch (orchestrator policy).
2. Resolve `huf/patches.txt` (keep both patches, PR's last) and re-apply the sidebar change onto develop's restructured nav (`filterItemsByCapability` + any-of capability support + Data item capability list).
3. Re-run the author's full validation on the rebased branch: `tsc --noEmit` / `npm run build` / ESLint, `py_compile`, and a real `bench migrate` (the Select-options failure mode only surfaces at migrate time).
4. Re-run the live end-to-end permission verification (create table → dump generated DocType permission rows per role → delete table) on the rebased branch.
5. Sequence the merge against #409 and #283 (§5).

## 8. Frappe-standard concerns

- **Native mechanism, good design choice:** record-level access uses Frappe's built-in `if_owner` permission rows instead of hand-rolled filtering — this means REST API, Desk, report, and list access are all covered by core enforcement, not just the custom endpoints.
- **Migration patch hygiene:** patch is registered in `patches.txt`, guards on `frappe.db.table_exists("Huf Data Table")`, and wraps the sync in try/except — correct for fresh installs. After rebase it must remain the last line of `patches.txt`.
- **Two sources of truth for capabilities:** the `CAPABILITIES` dict in `huf/permissions.py` and the static `Select` options in `huf_role_permission.json` must both list the 6 new capabilities. The author was bitten by this (Frappe validates Select options before Python `validate()`); any future rebase/edit must keep them in sync.
- **`ignore_permissions=True` usage:** the sync reads Huf Roles/permissions and saves DocTypes with `ignore_permissions=True`. Acceptable here (system-level sync invoked from guarded entry points), but reviewers should confirm all callers (`apply_data_permissions`, `create_data_table`, `HufRole.on_update`, patch) are themselves guarded or trusted.
- **Performance:** `HufRole.on_update` rebuilds permission rows for **every** HF DocType on every role save (N × `dt.save()`). Fine at current table counts; worth a comment/TODO if table count grows.
- **DocType `permissions` rewrite is destructive:** `dt.set("permissions", new_permissions)` replaces the whole child table — any manual permission customization on an HF DocType is silently lost on the next sync. Should be documented behavior.
- Frontend must pass the repo's strict TypeScript build (`tsc -b` fails on unused imports/vars) — relevant when re-applying the sidebar change.

## 9. Security, migration, compatibility, and regression risks

- **Security (positive):** closes a real authorization gap — today any non-admin gets `PermissionError` on data-table records while the UI implies access, and schema-mutation endpoints (`create/update/delete_data_table`) have **no** capability check at all on develop. Server-side guards + native `if_owner` rows are genuine enforcement, not UX-only gating.
- **Lockout risk:** a wrong capability string or a sync bug could strip legitimate access to all HF DocTypes. Mitigations present: System Manager row always preserved; Huf Admin gets all capabilities; per-table failures logged and skipped. The author's live verification covered the four default roles.
- **Migration risk (moderate):** the backfill patch rewrites permission rows of every existing HF DocType at migrate time. Sites that manually customized HF DocType permissions lose those customizations. Behavior is intentional but must be called out in merge notes.
- **Regression risk (visibility):** users who previously saw the Data sidebar item via `agent.view_all` but hold no `data.*` capability lose the menu item until roles are re-seeded/updated. Seeding only runs at install for new roles — verify existing sites' Huf Role docs actually gain the new default rows (the seed defaults in `DEFAULT_ROLE_CAPABILITIES` apply at install; existing deployments need the patch/role-save path to propagate).
- **Compatibility:** no breaking API changes; `apply_data_permissions` is additive. `table_name` regex validation is a new constraint — rejects names previously accepted (e.g. containing dots/slashes); acceptable hardening, low blast radius.
- **Hook ordering:** `huf_role.py` imports `huf_data_table.permissions` at module level; safe (no circular import — `huf_data_table/permissions.py` only imports `huf.permissions`).

## 10. Required tests

- `python3 -m py_compile` on all touched/new Python files.
- `cd frontend && npx tsc -b && npx vite build` and ESLint on the 3 changed TSX files (author: clean pre-rebase; must re-verify post-rebase).
- **Real `bench migrate`** against a site with (a) no data tables (patch no-op path) and (b) pre-existing HF tables (backfill path) — the Select-options class of bug only appears here.
- Live end-to-end (author's original plan, repeat post-rebase): create a table via `create_data_table`, dump generated DocType permissions, assert rows match design — System Manager full CRUD; Huf Viewer read-own only; Huf User view-all + create + edit-own row; Huf Manager full CRUD all records — then delete the table.
- RBAC spot checks: user without `data.tables.manage` gets 403 on `create_data_table`/`apply_data_permissions` and the access-denied card on the builder page; user with only `data.records.view_own` sees own records via REST (`if_owner` enforcement) but not others'.
- No existing automated suite covers this; none required by repo convention (frontend has no routing/permission tests; backend has `test_huf_data_table.py` for schema ops — consider adding a permission-row assertion there as optional follow-up).

## 11. Recommended disposition

**Repair — rebase through a new owned branch onto `develop`, resolve the two conflicts, then Continue to merge.**

Rationale: the PR fixes two real, still-live defects (one an authorization gap), the design uses Frappe-native mechanisms, the author already did live validation including a real `bench migrate`, and 8 of 10 files merge cleanly. Both conflicts are bounded and mechanical. Do **not** Close or Replace — no other PR covers finding 1.6. Do not merge as-is — CONFLICTING. Sequence relative to #409 (complementary) and #283 (sidebar restructure): landing #346 soon minimizes re-work; if #283 lands first, budget a second sidebar re-application.

## 12. Phases and atomic subtasks

**Phase A — Rebase & conflict repair**
- **A1.** Create owned branch from `origin/develop`; rebase the 2 head commits (`c4d46f51`, `7298e572`); push-free handoff per orchestrator policy.
  - Difficulty: easy · Risk: low · Uncertainty: low · Type: git/mechanical
- **A2.** Resolve `huf/patches.txt`: keep `fix_agent_message_status` and append `sync_data_table_permissions` last.
  - Difficulty: trivial · Risk: low · Uncertainty: low · Type: git/mechanical
- **A3.** Resolve `frontend/src/components/app-sidebar.tsx`: extend develop's `filterItemsByCapability` to support `string | string[]` (any-of semantics) and set the Data item to `["data.tables.manage", "data.records.view_own", "data.records.view_all"]`; preserve develop's restructured nav and any capability corrections already landed from #409.
  - Difficulty: medium · Risk: medium (wrong capability = visibility lockout; losing #409 fixes = regression) · Uncertainty: medium (depends on whether #409 lands first) · Type: code-edit

**Phase B — Verification**
- **B1.** Frontend `tsc -b && vite build` + ESLint; `py_compile` all Python files.
  - Difficulty: easy · Risk: low · Uncertainty: low · Type: build/test
- **B2.** Real `bench migrate` on a site with existing HF tables (backfill path) + fresh-install no-op path.
  - Difficulty: medium · Risk: medium (Select-options/migration failures only surface here) · Uncertainty: low · Type: live migration QA (needs bench environment reservation)
- **B3.** Live E2E permission verification per §10 (create table → assert permission rows for all 4 roles → RBAC 403 checks → delete table).
  - Difficulty: medium · Risk: low · Uncertainty: low · Type: manual/live QA (same environment as B2)

**Phase C — Sequencing & landing**
- **C1.** Coordinate merge order with #409 and #283; re-resolve sidebar if #283 lands first.
  - Difficulty: easy · Risk: low · Uncertainty: medium (external timing) · Type: coordination

## 13. Dependency graph

```
A1 (rebase onto develop)
 ├─ A2 (patches.txt resolution)
 └─ A3 (sidebar re-application)        ── B1 (build/lint/compile)
                                          └─ B2 (bench migrate, env) ── B3 (live RBAC QA) ── C1 (sequenced merge)
```

A2 and A3 are independent files and may run in parallel under one worker; B1 needs both; B2/B3 share one bench environment and run sequentially; C1 is a merge-train decision, not code.

## 14. Acceptance criteria (for the repair work)

1. Head rebased on current `origin/develop`; GitHub reports mergeable (no conflicts).
2. `huf/patches.txt` ends with `huf.patches.v1.sync_data_table_permissions` and retains `huf.patches.v1.fix_agent_message_status`.
3. `app-sidebar.tsx` keeps develop's full restructured nav (Artifacts, Console, Integration Services, and any #409 capability corrections) **plus** the Data item gated on any of the three `data.*` capabilities via a `string | string[]`-capable filter.
4. `tsc -b && vite build` pass; ESLint clean on changed files; `py_compile` clean.
5. `bench migrate` succeeds on a site with pre-existing HF tables and no-ops on a fresh install.
6. Live check: generated HF DocType permission rows match the design matrix (System Manager full; Huf Manager full; Huf User view-all/create/edit-own; Huf Viewer view-own); users without `data.tables.manage` get 403 on schema endpoints; `if_owner` filtering verified over REST for a view-own user.
7. No scope creep: route-level gating and other sidebar capability corrections stay with #409; audit finding 1.6 only.
