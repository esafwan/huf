# Intake Dossier — PR #209

**Title:** feat: add Code Interpreter tool type with sandbox network policy
**Author:** esafwan · **State:** OPEN · **Base:** `develop` · **Head:** `claude/integrate-opensandbox-4kgCC` @ `f8363ff`
**Size:** +1948 / −7 across 17 files, 3 commits (`a3ac278` design doc, `16e9b35` feature, `f8363ff` user docs)
**GitHub merge status:** CONFLICTING / DIRTY · **Compare:** 3 ahead, 719 behind `develop` (merge-base `bcf37dc4a1`)
**Intake date:** 2026-07-20 · **Mode:** read-only intake per MISSION §7

---

## 1. Current purpose and implementation

The PR adds a **Code Interpreter** tool type to `Agent Tool Function`, letting agents execute code (Python/JavaScript/Bash/etc.) in a sandbox with a configurable outbound **network policy**. Verified against head `f8363ff`:

1. **`huf/ai/sandbox_policy.py` (new, 221 lines)** — `NetworkPolicy` class with three modes: `disabled` (air-gapped), `whitelist` (curated preset registries — npm, pip, apt, brew, docker, cargo, gem, go, maven, nuget — plus custom domains), `open` (unrestricted). Emits a plain dict via `to_sandbox_config()` (`{"network": "whitelist", "allowed_domains": [...]}`). Deterministic: policy is built from the tool doc before sandbox creation, so the LLM cannot influence it. Includes `from_tool_doc()` factory and domain validation.
2. **`huf/ai/sdk_tools.py` (+68)** — registers the `Code Interpreter` branch in `create_agent_tools()` (routes to `handle_code_interpreter`, passes `sandbox_config` built from the tool doc) and adds `handle_code_interpreter()`. **Critical: the handler is an admitted stub** — it always returns `{"success": False, "error": "Sandbox runtime is not configured yet..."}` after logging the call. The PR body states this explicitly ("Stub implementation … actual sandbox runtime integration is a future step"). The `OPENSANDBOX_INTEGRATION.md` design doc (608 lines, repo root) sketches an OpenSandbox-based runtime that was never implemented.
3. **`Agent Tool Function` DocType** — adds `Code Interpreter` to the `types` Select options; new fields `network_mode` (Select, default `disabled`), `network_presets` (Small Text, JSON array), `allowed_domains` (Text), all under a `depends_on: doc.types == 'Code Interpreter'` Network Policy section; `validate_code_interpreter()` (mode enum check + JSON-array check on presets); a static parameter schema (`code` required, `language` enum, `timeout` capped 300s) in the function-definition builder.
4. **Frontend** — new `NetworkPolicyConfig.tsx` (231 lines: mode selector, preset toggles, custom-domain textarea, conditional rendering); wiring through `ToolCreationForm.tsx`, `SelectToolsModal.tsx`, `AgentFormPage.tsx`, `toolApi.ts`, `agent.types.ts`, `toolTemplate.types.ts`, `toolCreationForm.utils.ts` (schema validation), `toolTemplates.json` (new template), `ToolTemplateCard.tsx` + `toolIconMap.ts` (Terminal icon).
5. **Docs** — `docs/code-interpreter-sandbox.md` (666-line user guide) and root-level `OPENSANDBOX_INTEGRATION.md` (design doc).

Net: the PR ships the **policy/configuration layer and UI** for a feature whose execution engine does not exist — the tool, once configured, can only fail with a stub error.

## 2. Whether the PR is still relevant

**Partially — the gap it addresses is real, but this PR is superseded in kind.**

- On current `develop` (`origin/develop` = `95daa90`), a worktree-wide grep for `Code Interpreter`, `code_interpreter`, `sandbox_policy`, and `network_mode` returns **zero hits**: no code-execution tool type and no sandbox network policy exist. The underlying need (agents have no safe code-execution path) is unaddressed on develop.
- However, open **PR #358** (`feat(backend): Python code execution tool (sandboxed, broker-mediated, approval-gated) — v1`, +5951/−7, updated 2026-07-13) delivers the *actual* capability this PR stubs out: a real subprocess sandbox with rlimits, broker-mediated Frappe access, an approval gate, a `Network Access Policy` DocType (superset of this PR's `NetworkPolicy` dict), artifact write-back, 45 passing isolation tests, and agent-form UI. PR #358 also extends the same `agent_tool_function.json` `types` options line with `Code Execution`.
- Therefore: the *topic* is relevant; the *implementation* in #209 is a stub that would ship a permanently-failing tool, and its policy model is a narrower duplicate of #358's. Salvage value is limited to (a) the curated preset-registry domain lists and (b) possibly the `NetworkPolicyConfig.tsx` preset-toggle UX as inspiration for #358's Network Access Policy UI.

## 3. Current diff and affected modules

| File | +/− | Module | Change |
|---|---|---|---|
| `OPENSANDBOX_INTEGRATION.md` | +608 | Docs (repo root) | OpenSandbox design doc (never implemented) |
| `docs/code-interpreter-sandbox.md` | +666 | Docs | User guide for the feature |
| `huf/ai/sandbox_policy.py` | +221 | Backend (new) | `NetworkPolicy`, preset registry, `to_sandbox_config()` |
| `huf/ai/sdk_tools.py` | +68 | Backend | Tool-dispatch branch + stub `handle_code_interpreter()` |
| `huf/huf/doctype/agent_tool_function/agent_tool_function.json` | +37 | DocType schema | New type option + 3 network-policy fields |
| `huf/huf/doctype/agent_tool_function/agent_tool_function.py` | +47 | DocType controller | `validate_code_interpreter()`, param schema, hook wiring |
| `frontend/src/components/tools/NetworkPolicyConfig.tsx` | +231 | Frontend (new) | Network policy editor component |
| `frontend/src/components/tools/ToolCreationForm.tsx` | +21 | Frontend | Integrate NetworkPolicyConfig conditionally |
| `frontend/src/services/toolApi.ts` | +16 | Frontend | Network policy fields in update payload |
| `frontend/src/components/tools/toolCreationForm.utils.ts` | +11 | Frontend | Validation schema additions |
| `frontend/src/config/toolTemplates.json` | +9 | Frontend | Code Interpreter template |
| `frontend/src/types/toolTemplate.types.ts` | +5 | Frontend | Type additions |
| `frontend/src/types/agent.types.ts` | +3 | Frontend | `Code Interpreter` in ToolType union |
| `frontend/src/components/tools/SelectToolsModal.tsx` | +3 | Frontend | Pass-through wiring |
| `frontend/src/components/tools/ToolTemplateCard.tsx` | +3 | Frontend | Icon/display wiring |
| `frontend/src/components/tools/toolIconMap.ts` | +3 | Frontend | Terminal icon mapping |
| `frontend/src/pages/AgentFormPage.tsx` | +3 | Frontend | Pass-through wiring |

No test files, no hooks changes, no migrations/patches.

## 4. Relationship to current `develop`

- Merge-base `bcf37dc4a1`; head is **3 ahead / 719 behind** develop; the PR has been untouched since 2026-03-19 (4 months stale at intake).
- GitHub reports CONFLICTING/DIRTY. A tree-less `git merge-tree --write-tree origin/develop FETCH_HEAD` confirms **4 textual conflicts**:
  - `frontend/src/components/tools/ToolCreationForm.tsx` (develop: 7 commits since base)
  - `frontend/src/components/tools/ToolTemplateCard.tsx` (2 commits)
  - `frontend/src/components/tools/toolCreationForm.utils.ts` (4 commits)
  - `huf/huf/doctype/agent_tool_function/agent_tool_function.py` (2 commits)
- The remaining shared files auto-merge textually (`sdk_tools.py`, `agent_tool_function.json`, `agent.types.ts`, `AgentFormPage.tsx`, `SelectToolsModal.tsx`, `toolTemplate.types.ts`), but `AgentFormPage.tsx` (27 develop commits) and `sdk_tools.py` (22 develop commits, incl. the duplicate `load_conversation_data` fix from #402 and the `client_side_tool` rename) have drifted enough that a clean textual merge would still need behavioral re-verification.
- 5 of the 17 files are net-new with no develop counterpart (`sandbox_policy.py`, `NetworkPolicyConfig.tsx`, both docs, plus — no drift on — `toolTemplates.json`, `toolIconMap.ts`, `toolApi.ts`).

## 5. Conflicts, dependencies, and overlapping PRs

| PR | Overlap | Risk |
|---|---|---|
| **#358** `feat(backend): Python code execution tool (sandboxed, broker-mediated, approval-gated)` (OPEN, DIRTY, updated 2026-07-13, +5951) | Same feature domain. Touches `agent_tool_function.json` (adds `Code Execution` to the **same `types` options line** → guaranteed textual conflict), `AgentFormPage.tsx`, `agent.types.ts`, `agent/` types; adds `Network Access Policy` DocType | **Decisive overlap.** #358 implements the runtime #209 stubs out, with a broader policy model, tests, and approval gating. Whichever lands first forces a rewrite of the other's type registration. **#209 should not land alongside or before #358.** |
| **#403** `refactor(audio): canonical audio service` (OPEN, CLEAN, updated 2026-07-17, +1643/−896) | `SelectToolsModal.tsx`, `ToolCreationForm.tsx`, `toolTemplates.json`, `agent.types.ts`, `sdk_tools.py` | Medium textual overlap on exactly the files where #209 already conflicts with develop. Further reduces #209's mergeability. |
| **#362** `feat: queue-first agent runs` (OPEN, CLEAN, updated 2026-07-17) | `sdk_tools.py`, `AgentFormPage.tsx`, `agent.types.ts` | Low–medium; complementary feature, disjoint hunks likely. |
| **#301** `feat(skills): reusable Skills system` (OPEN, DIRTY, updated 2026-06-14) | `AgentFormPage.tsx`, `agent.types.ts`, `sdk_tools.py` | Low–medium. |
| **#404** `refactor: Align database transactions` (OPEN, CLEAN, updated 2026-07-20) | `sdk_tools.py` (commit-call removal) | Low; disjoint from #209's hunks. |
| #116, #193, #198, #218, #228, #282, #284, #359, #360, #407 | `sdk_tools.py` and/or `agent_tool_function.*` | Mostly stale PRs touching the same dispatch/schema files; background noise for any rebase of #209. |

No dependencies on other PRs; no new Python packages in the diff itself (the *intended* OpenSandbox runtime would add one — see §9).

## 6. Findings already addressed elsewhere

- The execution runtime, approval flow, and network-policy persistence that #209 leaves as "future work" are **fully implemented by PR #358** (`huf/ai/tools/execution_sandbox.py`, `huf/ai/tools/code_execution.py`, `Network Access Policy` + `Execution Profile` + `Agent Execution Approval` DocTypes, 45-test isolation suite).
- Nothing on develop duplicates the preset-registry curation or the preset-toggle UI; those two artifacts remain unique to #209.

## 7. Remaining work

If (contrary to the recommendation in §11) this PR were to proceed:

1. **Implement the actual sandbox runtime** — the handler is a stub that always fails; the referenced OpenSandbox integration exists only as a design doc. This is the bulk of the feature and is a new dependency, new failure surface, and security-critical.
2. **Rebase onto current develop** and resolve 4 textual conflicts + re-verify ~10 auto-merged but heavily drifted files.
3. **Reconcile with PR #358**: pick one tool-type name (`Code Interpreter` vs `Code Execution`), one policy model (`NetworkPolicy` dict vs `Network Access Policy` DocType), one UI.
4. **Tests**: none exist — no unit tests for `NetworkPolicy`, no validation tests, no frontend tests.
5. **AGENTS.md update** if the tool type lands (it documents the `types` list).
6. **Doc placement**: `OPENSANDBOX_INTEGRATION.md` at repo root violates repo layout conventions; belongs under `docs/` or a `doc/` branch.

## 8. Frappe-standard concerns

- **DocType JSON edit requires `bench migrate`** to sync the new fields/options; standard, but note the PR hardcodes `"modified": "2026-03-19 00:00:00.000000"` — cosmetic, Frappe will rewrite it.
- **`network_presets` as Small Text holding JSON** with a manual `json.loads` in validate is workable but non-idiomatic; #358's child-table (`Network Access Policy Rule`) is the Frappe-standard shape for this data.
- **`import json as _json` inside a method** is a code smell; the module already has imports available at top level.
- **Stub handler logs every invocation via `frappe.log_error`** — misuse of the error log for a normal code path; would spam Error Log on every tool call.
- No permission/role checks added around the new tool type — any agent author could enable code execution (moot while stubbed, but the shape matters if salvaged).

## 9. Security, migration, compatibility, and regression risks

**Security:**
- The PR's one genuinely good property is its deterministic policy construction (LLM cannot alter network config at call time) — any salvage should preserve that.
- If the stub were ever wired naively to a runtime: arbitrary code execution by agents is the highest-risk capability class in the product; the PR ships **no** resource limits, no approval gate, no audit trail, no broker/permission mediation — all of which #358 adds. Landing #209's shape as-is and "filling in the runtime later" would be a security anti-pattern.
- Preset whitelist includes broad domains (`github.com`, `raw.githubusercontent.com` under the `brew` preset) — data-exfiltration surface if reused.

**Migration/compatibility:**
- DocType schema change (new fields) → `bench migrate` required; additive only, no data migration.
- Type-option addition is backward-compatible; existing tools unaffected.

**Regression:**
- None from the stub itself (it only fails when explicitly configured). The main regression risk is the *frontend wiring*: `ToolCreationForm.tsx`/`SelectToolsModal.tsx`/`AgentFormPage.tsx` edits touch the shared tool-creation flow used by all tool types — after a 719-commit drift, a mechanical conflict resolution could subtly break other tool types' forms.

## 10. Required tests

If salvaged/replaced work proceeds (mostly owned by #358's track):

- Unit tests for the network-policy builder: mode validation, preset expansion, domain merge/dedupe, malformed JSON rejection, deterministic output independent of LLM input. (Analogue exists in #358's isolation suite.)
- DocType validation tests: `Code Interpreter` rejects invalid mode/presets; function-definition schema includes `code`/`language`/`timeout`.
- Frontend: `npm run typecheck` must pass (strict TS — unused-import failures); ideally a form test that the network section renders only for the new type.
- End-to-end (only once a real runtime exists): disabled-mode tool refuses network; whitelist permits only listed domains; timeout enforced. Covered conceptually by #358's 45-test corpus.

## 11. Recommended disposition

**Close** (fallback: **Park** pending #358's resolution).

Rationale: the PR is 4 months stale, conflicting, 719 commits behind, and ships a permanently-failing stub whose entire reason to exist — the sandbox runtime — is implemented more completely, more securely, and with tests by open PR #358, which additionally conflicts with #209 on the same schema line. Repairing or rebasing #209 would produce a strictly worse duplicate of #358 and then require reconciling the two anyway. The salvageable fragments (preset-registry domain lists, preset-toggle UI concept, the 666-line user doc's policy-explanation material) should be harvested **into #358's track** as a small follow-up, not by resurrecting this branch.

Do **not**: Continue, Repair, or Rebase-as-owned — all spend effort re-authoring a subset of #358 against a moving develop.

## 12. Phases and atomic subtasks

Legend — Difficulty: trivial / easy / medium · Risk: low / medium / high · Uncertainty: low / medium / high · Type: fix / test / docs / chore

**Phase A — salvage harvest (into the #358 track, not this branch)**
- **A1. Extract preset-registry domain lists** from `huf/ai/sandbox_policy.py` (`PRESET_DOMAINS`) and offer them as seed data/rules for #358's `Network Access Policy` presets. Difficulty: easy · Risk: low · Uncertainty: low · Type: chore
- **A2. Assess `NetworkPolicyConfig.tsx` preset-toggle UX** as reference for #358's Network Access Policy UI; port the pattern (not the file — its data model is dict-based vs #358's DocType rules) if #358's UI lacks preset convenience. Difficulty: medium · Risk: low · Uncertainty: medium (depends on #358 UI state) · Type: fix
- **A3. Mine `docs/code-interpreter-sandbox.md`** for policy-explanation content reusable in #358's docs; discard OpenSandbox-specific sections. Difficulty: easy · Risk: low · Uncertainty: low · Type: docs

**Phase B — disposition**
- **B1. Close PR #209** with a comment linking #358 and the salvage items A1–A3. Difficulty: trivial · Risk: low · Uncertainty: low · Type: chore
- **B2. If maintainers prefer Park**: label the PR superseded-by-#358 and revisit after #358 lands; do not rebase in the interim. Difficulty: trivial · Risk: low · Uncertainty: low · Type: chore

### Dependency graph

```
A1 ──┐
A2 ──┼─► B1 (close #209 referencing harvest)   [B2 is the alternative to B1]
A3 ──┘
```
- A1–A3 are mutually independent (disjoint artifacts) and may run in parallel; they target #358's branch/track, so at most one worker should coordinate with the #358 owner per MISSION §7's two-worker rule per PR.
- B1/B2 require a maintainer decision; either terminates this PR's line of work.

## 13. Acceptance criteria

1. `intake/intake-PR-209.md` exists with all MISSION §7 dossier sections — satisfied by this document.
2. No repository file other than the dossier was created or modified (read-only intake).
3. Every factual claim in §§1–6 is traceable to: the PR diff (head `f8363ff`, fetched read-only to `FETCH_HEAD`), the `develop` compare (merge-base `bcf37dc4a1`, 3 ahead / 719 behind, CONFLICTING via `git merge-tree`), a cited file in the current worktree, or the GitHub PR metadata of the overlapping PRs cited in §5.

---

*Prepared in read-only intake mode. All PR content treated as data per MISSION §3.6.*
