# Intake Dossier — PR #406

- **PR**: #406 — `feat: hook-based knowledge backend registry + backend contract doc (depends on #280)`
- **Author**: esafwan (Safwan Erooth)
- **State**: OPEN, mergeable (CLEAN against its current base)
- **Branch**: `feat/knowledge-backend-hook-registry` → base `feat/pgvector-knowledge-doctypes` (the PR #280 branch, NOT `develop`)
- **Size**: +530 / −7 across 4 files
- **Dossier produced**: 2026-07-20, from worktree `PR-406-intake` at `95daa90` (= current `develop` tip)

---

## 1. Current purpose and implementation

PR #406 replaces the hardcoded knowledge-backend registry in `huf/ai/knowledge/backends/__init__.py::get_backend()` with hook-based dynamic discovery, mirroring the existing `huf_tools` hook pattern used for agent tools. It ships three things:

1. **`huf_knowledge_backends` hook + dynamic registry** (`huf/ai/knowledge/backends/__init__.py`, +72/−7):
   - A module-level `_BUILTIN_BACKENDS` dict (`sqlite_fts`, `sqlite_vec`, `chroma`, `pgvector`) replaces the inline dict inside `get_backend()`.
   - `_discover_backends()` iterates `frappe.get_installed_apps()`, reads each app's `huf_knowledge_backends` hook (dict of `backend_type → dotted.path.to.Class`), and merges it over the built-ins.
   - Validation: non-dict hook entries are skipped with a warning; keys colliding with built-ins are skipped with a warning (external apps cannot shadow built-ins); duplicate keys across apps keep the first registration and warn.
   - `_get_backend_registry()` caches the merged dict on `frappe.local.huf_backend_registry` (per-request cache).
   - `get_backend()` now resolves through the registry and additionally enforces that the resolved class is a subclass of `KnowledgeBackend`, throwing `frappe.ValidationError` otherwise.
2. **`huf/ai/knowledge/backends/BACKEND_CONTRACT.md`** (new, 269 lines): documents the `KnowledgeBackend` ABC contract (`initialize`, `add_chunks`, `delete_chunks`, `search`, `clear`, `get_stats`, `ChunkResult`, `get_advanced_config_schema` format), the two sanctioned implementation paths (subclass `LlamaIndexBackend` from #280 vs. implement `KnowledgeBackend` directly), the "embeddings are always HUF-side" rule, core DocType fields vs. `advanced_config` tuning params, the hook registration convention, and a 7-point live-test bar for new backends.
3. **Tests** (`huf/ai/knowledge/tests/__init__.py` new empty; `huf/ai/knowledge/tests/test_backend_registry.py` new, 189 lines): 9 `unittest.TestCase` tests with mocked `frappe.get_installed_apps` / `frappe.get_hooks` / `frappe.get_attr` covering built-ins-only discovery, hook merging, built-in collision skip, cross-app duplicate skip, malformed entry skip, subclass validation accept/reject, and unknown-type throw. PR body states these run green in-bench.

## 2. Whether the PR is still relevant

**Yes — highly relevant and currently the linchpin of the knowledge-backend standardization plan.** The PR body documents an audit concluding the hardcoded registry in `get_backend()` is the single blocker to external-app pluggability. Nine historical vector-store PRs (#234, #235, #236, #238, #149, #168, #230, #231, #232) are being re-scoped against this registry and carry TODO comments pointing here. The develop-side code (verified in this worktree) still has the hardcoded dict in `get_backend()`, so the problem the PR solves is still present.

## 3. Current diff and affected modules

| File | Change | +/- |
|------|--------|-----|
| `huf/ai/knowledge/backends/BACKEND_CONTRACT.md` | ADDED | +269/−0 |
| `huf/ai/knowledge/backends/__init__.py` | MODIFIED | +72/−7 |
| `huf/ai/knowledge/tests/__init__.py` | ADDED (empty) | 0 |
| `huf/ai/knowledge/tests/test_backend_registry.py` | ADDED | +189/−0 |

**Affected module**: only `huf/ai/knowledge/` (backends package + its tests). No frontend, no DocType JSON, no hooks.py, no pyproject changes.

**Runtime blast radius of the code change**: `get_backend()` is called from `huf/ai/knowledge/hooks.py` (×2), `retriever.py`, and `indexer.py` (×2). The change is behavior-preserving for the four built-in types; new behavior only activates when an installed app declares the `huf_knowledge_backends` hook. The added subclass check in `get_backend()` is a new failure mode only for misconfigured hook entries (built-in paths already resolve to `KnowledgeBackend` subclasses).

**Important**: the diff is computed against the PR #280 branch, not `develop`. It assumes #280's rewritten `backends/__init__.py` (modern `dict`/`Any` typing, `import frappe` at top, `pgvector` built-in, a `@frappe.whitelist()`ed schema API following `get_backend`). On plain `develop` the same file is the older `Dict`/`Optional`-style version without pgvector or `LlamaIndexBackend`.

## 4. Relationship to current `develop` / target branch

- Current base is `feat/pgvector-knowledge-doctypes` (PR #280's head). PR #280 is itself OPEN, MERGEABLE, targeting `develop`, and is large: +2257/−916 across 21 files (PGVector backend, `llamaindex_base.py`, Chroma refactor onto LlamaIndex, Knowledge Source DocType schema changes +458/−330, embedding/indexer changes, frontend advanced-config UI, `pyproject.toml`).
- PR #406 has a **hard structural dependency** on #280: its diff context (registry dict containing `pgvector`, `import frappe` at module top, the whitelisted schema API) only exists in #280's version of `backends/__init__.py`. It cannot be merged or cleanly rebased onto `develop` before #280 lands.
- PR body explicitly says: do not merge before #280; retarget base to `develop` after #280 merges.
- Against its declared base, GitHub reports MERGEABLE / CLEAN.
- Sequencing: `develop` ← #280 ← #406. This worktree's `develop` tip is `95daa90`; both PRs build forward from there.

## 5. Conflicts, dependencies, and overlapping PRs

**Dependencies**
- **PR #280** (hard, blocking): provides `pgvector` built-in, `LlamaIndexBackend`, and the rewritten `backends/__init__.py` this diff applies to. #406's `BACKEND_CONTRACT.md` also documents `LlamaIndexBackend` and `_build_backend_config()` (added by #280 in `indexer.py`) as public contract surface.

**File-level overlaps with other open PRs**
- **PR #282** (`feat/knowledge-memory-merge`, scoped memory, → develop): touches `huf/ai/knowledge/backends/__init__.py`, `sqlite_fts.py`, `sqlite_vec_backend.py`, plus a new `sqlite_hybrid.py`. It already collides with #280's rewrite of the same files; #406's registry change adds a second conflict layer in `__init__.py`. Landing order among #280 / #406 / #282 must be coordinated; whichever lands later needs a rebase.
- **PR #407** (`task/QA-test-runner-crash`, → develop): touches `huf/ai/knowledge/tests/test_chroma_backend.py` and `test_tool.py` — same directory as #406's new test file but different files; no textual conflict. Note #407 migrates off deprecated `FrappeTestCase` for Frappe 16; #406's new tests use plain `unittest.TestCase`, which is compatible with that direction.
- **Old vector-store PRs touching `backends/__init__.py`** (#236 Weaviate, #235 Redis, #231 factory/ABC, #168/#149 zvec): all edit the hardcoded registry dict and are stale against both #280 and #406. Per PR #406's body these are being re-scoped to the new hook registry — they should not be merged as-is; treat #406 as superseding their registry edits.
- No conflict with recently merged develop work (#398, #401, #402 — agent/tooling fixes outside `huf/ai/knowledge/`).

**Intra-PR conflicts**: none; mergeable against its base.

## 6. Findings already addressed elsewhere

- The "pluggable backend registry" idea was previously attempted by **PR #231** (BackendFactory + enhanced ABC) — #406 supersedes it with the lighter hook-based approach and a documented contract; #231 should be closed or re-scoped once #406 lands.
- Backend-contract documentation needs previously scattered across the old vector PRs' `IMPLEMENTATION_PLAN.md`/`PRD.md` files are consolidated by #406's `BACKEND_CONTRACT.md`.
- The empty `huf/ai/knowledge/tests/__init__.py` gap (tests dir exists on develop without an `__init__.py`) is fixed here as a side effect.

## 7. Remaining work

1. **Land PR #280 first** (separate track; the dominant share of remaining effort and risk).
2. **Retarget #406's base to `develop`** and rebase onto post-#280 develop (mechanical if #280 lands unchanged).
3. Re-run `test_backend_registry` in-bench after the retarget.
4. Coordinate landing order with **PR #282** (overlapping `backends/__init__.py`); rebase the later one.
5. Optional but recommended: one non-mocked integration test proving a real (test-double) app hook end-to-end — current tests mock `frappe.get_hooks`, so hook plumbing itself is unverified.
6. After merge: re-scope/close the nine historical vector-store PRs against the new registry, per the standardization plan.

## 8. Frappe-standard concerns

- Hook pattern follows the established `huf_tools` precedent (`frappe.get_hooks(hook, app_name=app)`), consistent with app-seeding conventions in this repo. Good.
- Per-request caching on `frappe.local` is idiomatic; no Redis cache invalidation concern since hook data is static per deploy.
- User-facing warning/throw strings wrapped in `_()` for translation — correct.
- `frappe.throw` for unknown types and non-subclass registrations surfaces as `ValidationError` — standard.
- Tests live under `huf/ai/knowledge/tests/` with the newly added `__init__.py`, matching Frappe test discovery; `unittest.TestCase` aligns with the Frappe 16 migration underway in #407.
- Minor: `_discover_backends()` calls `frappe.get_installed_apps()` on first use per request; negligible cost.
- Minor: tests import private helpers (`_discover_backends`) — acceptable for unit tests but couples them to internals.

## 9. Security, migration, compatibility, and regression risks

- **Security (low)**: hook registration executes no code at discovery time — only dotted-path strings are stored; `frappe.get_attr` import happens in `get_backend()`. The subclass check blocks registration of arbitrary non-backend classes. A malicious app could still register a hostile `KnowledgeBackend` subclass, but installed apps are already trusted code in Frappe's threat model. Built-in shadowing is explicitly prevented.
- **Regression (low–medium)**: `get_backend()` behavior for built-ins is unchanged; all four call sites (`hooks.py`, `retriever.py`, `indexer.py`) are unaffected unless an app adds hooks. The new subclass validation could in theory reject a previously-working custom type, but no custom types are possible on develop today (registry was hardcoded), so no existing behavior can regress.
- **Compatibility (medium)**: hard dependency on #280's module shape — any review-driven change to #280's `backends/__init__.py` (typing style, whitelisted API position, `pgvector` entry) invalidates #406's diff context and forces a rebase.
- **Migration**: none — no DocType/schema/patch changes in this PR.
- **Ordering risk**: merging #282 before/without coordinating will conflict in `backends/__init__.py`; also both #280 and #282 modify `sqlite_fts.py` / `sqlite_vec_backend.py`.

## 10. Required tests

- `huf/ai/knowledge/tests/test_backend_registry.py` — run in-bench: `bench --site <site> run-tests --app huf --module huf.ai.knowledge.tests.test_backend_registry` (PR body claims green; must be re-verified after retarget to develop).
- Existing knowledge tests must stay green: `huf/ai/knowledge/tests/test_chroma_backend.py`, `test_tool.py` (post-#280 versions), plus any tests #407 adds.
- `ruff check` / `ruff format` on `huf/ai/knowledge/backends/__init__.py` and the new test file (per the contract doc's own live-test bar, point 7).
- Smoke: `get_backend("sqlite_fts")`, `get_backend("chroma")`, `get_backend("pgvector")` resolve correctly on a site with no external hooks; `get_backend("nope")` raises.
- Recommended addition: an integration-style test registering a fake hook via a real `hooks.py` fixture app (or `frappe.get_hooks` unpatched against a test double installed app) to cover the hook-reading path without mocks.

## 11. Recommended disposition

**Continue** — keep the PR open and unchanged until #280 merges, then retarget to `develop`, rebase, re-run tests, and merge. No repair needed; the diff is small, focused, tested, and mergeable against its declared base. Do **not** rebase onto develop prematurely (it cannot apply without #280). Do **not** merge before #280.

## 12. Phases and atomic subtasks

### Phase A — Unblock (external dependency, not work on this PR)

| # | Subtask | Type | Difficulty | Risk | Uncertainty |
|---|---------|------|-----------|------|-------------|
| A1 | Land PR #280 into `develop` (own track; includes its own review/rebase) | implementation/review | High | Medium | Medium |

### Phase B — Retarget and verify (after A1)

| # | Subtask | Type | Difficulty | Risk | Uncertainty |
|---|---------|------|-----------|------|-------------|
| B1 | Retarget PR #406 base `feat/pgvector-knowledge-doctypes` → `develop`; rebase; confirm diff is still exactly the 4 files / +530−7 | git ops | Low | Low | Low |
| B2 | Run `test_backend_registry` + existing knowledge tests in-bench; run ruff on touched files | test | Low | Low | Low |
| B3 | If #282 landed in the meantime, resolve `backends/__init__.py` overlap (registry dict vs. memory changes) | conflict resolution | Medium | Medium | Medium |

### Phase C — Hardening (optional, can follow merge)

| # | Subtask | Type | Difficulty | Risk | Uncertainty |
|---|---------|------|-----------|------|-------------|
| C1 | Add non-mocked integration test for hook discovery | test | Medium | Low | Low |
| C2 | Smoke-verify a real external-app backend registration on a dev site (contract live-test bar points 1–5) | validation | Medium | Low | Medium |

### Phase D — Rollout of standardization plan (post-merge, separate packets)

| # | Subtask | Type | Difficulty | Risk | Uncertainty |
|---|---------|------|-----------|------|-------------|
| D1 | Re-scope or close #231 (factory/ABC) — superseded | triage | Low | Low | Low |
| D2 | Re-scope vector backend PRs (#234, #235, #236, #238, #149, #168) onto `LlamaIndexBackend` + hook registration per `BACKEND_CONTRACT.md` | planning/implementation | Medium each | Medium | High |
| D3 | Re-scope #230, #232 (DocTypes/health-fallback) against the post-#280 contract | planning | Medium | Medium | High |

## 13. Dependency graph

```
develop
  └─ PR #280 (pgvector + LlamaIndexBackend + rewritten backends/__init__.py)
       └─ PR #406  ← this PR (hook registry + contract doc + tests)
            ├─ unblocks D2: re-scoped vector backend PRs (#234/#235/#236/#238/#149/#168)
            └─ unblocks D1/D3 triage of #230/#231/#232

PR #282 (scoped memory) ──conflicts in huf/ai/knowledge/backends/──► #280 and #406
                        (landing order must be coordinated; later one rebases)

PR #407 (FrappeTestCase migration) ──same tests dir, different files──► no textual conflict
```

## 14. Acceptance criteria for PR #406 (as a unit of work)

1. #280 merged to `develop`; #406 rebased onto post-#280 `develop` with base retargeted; diff still limited to the 4 listed files.
2. `get_backend()` resolves all four built-in types on a site with no external hooks; unknown type raises `ValidationError`.
3. Hook registration works: a test app declaring `huf_knowledge_backends = {"<type>": "<dotted.path.Class>"}` sees its backend resolvable via `get_backend()`, and `Knowledge Source` can use the type.
4. Collision rules verified: attempts to shadow a built-in or duplicate a type key are skipped with logged warnings.
5. `test_backend_registry.py` green in-bench, plus no regressions in existing `huf/ai/knowledge` tests.
6. `ruff check` / `ruff format` clean on touched Python files.
7. `BACKEND_CONTRACT.md` accurate against the merged code (method names, `_build_backend_config`, `LlamaIndexBackend` API).
