# Intake Dossier — PR #91: OpenAI tool pattern

- Source PR: https://github.com/tridz-dev/huf/pull/91
- Head branch: `cursor/openai-tool-pattern-8df2` (single commit `6585896`)
- Base branch: `develop`
- Author: @esafwan (generated via Cursor background agent)
- State: OPEN · Created 2025-12-29 · GitHub mergeable: MERGEABLE · mergeStateStatus: UNSTABLE (CI checks failing)
- Intake date: 2026-07-20 · Intake base: `develop` @ `95daa90`

## 1. Current purpose / implementation

PR #91 is a **documentation-only PR**. It adds three new Markdown files under a
top-level `docs/` directory (+1192 lines, 0 deletions, no code):

- `docs/OPENAI_CONTAINER_TOOLS_PLAN.md` (491 lines) — implementation plan for
  adding OpenAI Code Interpreter **container management** as agent tools.
- `docs/OPENAI_CONTAINER_TOOLS_EXAMPLE.md` (587 lines) — near-complete example
  code for the proposed module and handlers.
- `docs/OPENAI_CONTAINER_TOOLS_SUMMARY.md` (114 lines) — executive summary of
  the plan, design decisions, alternatives, and open questions.

The proposed feature: automatically inject four tools — `create_container`,
`list_containers`, `retrieve_container`, `delete_container` — for any agent
whose provider is OpenAI, wrapping LiteLLM's container APIs
(`litellm.create_container()` etc.). The plan recommends:

- **Option A, automatic tool injection**: a provider check inside
  `create_agent_tools()` in `huf/ai/sdk_tools.py` that appends container tools
  when `AI Provider.provide_name` is `openai` (rejected alternatives: manual
  tool configuration; provider restrictions in the DocType schema).
- A new module `huf/ai/container_tools.py` with the four functions, API key
  pulled from the `AI Provider` DocType password field.
- JSON schemas, error handling, and pagination for each tool.

There is **no code change** in this PR — it is a design/plan document plus
reference example code only.

## 2. Relevance (accuracy against current `develop`)

The **problem statement is still valid** — no container-management or
Code Interpreter capability exists on `develop` today:

- No `huf/ai/container_tools.py`; a case-insensitive search for
  `container|code_interpreter` across `huf/ai/` finds only unrelated CSS/chart
  matches.
- `create_agent_tools(agent)` still exists (`huf/ai/sdk_tools.py:73`), so the
  plan's named integration point is real.

However, the **integration approach described in the plan is stale**:

- Since December 2025, `create_agent_tools()` has been restructured. It now
  loads MCP tools from `agent_mcp_server` and resolves native tools through
  `PermissionAwareToolRegistry.get_allowed_tools(agent, frappe.session.user)`
  (`huf/ai/sdk_tools.py:97-101`). The plan's "append tools directly for OpenAI
  agents" pattern would **bypass the permission-aware tool registry** added
  since — an architectural and security regression if implemented verbatim.
- The repo now has a "System Available" built-in-tools pattern
  (`ocr_document`, `generate_image`, `generate_audio` in `sdk_tools.py`,
  documented in `AGENTS.md`) that is a more natural home for this capability
  than ad-hoc provider-conditional injection in `create_agent_tools()`.
- The plan's environment assumptions also drifted: the PR branch pins
  `litellm>=1.0.0`, while `develop` pins `litellm>=1.0.0,!=1.82.7,!=1.82.8`.
- **Unverified dependency claim**: the plan and example code rely on LiteLLM
  exposing `create_container` / `list_containers` / `retrieve_container` /
  `delete_container` (sync + async). This was not verified against the pinned
  LiteLLM range during intake; feasibility must be confirmed before any
  implementation.

In short: the feature idea remains unimplemented and relevant, but the
documented implementation path predates the permission-aware tool registry and
needs redesign, not just rebasing.

## 3. Diff and affected modules

- Files changed: 3, all new, all documentation:
  - `docs/OPENAI_CONTAINER_TOOLS_PLAN.md` (+491)
  - `docs/OPENAI_CONTAINER_TOOLS_EXAMPLE.md` (+587)
  - `docs/OPENAI_CONTAINER_TOOLS_SUMMARY.md` (+114)
- Affected modules: none at runtime. No Python, DocType, frontend, config, or
  CI impact.
- Placement concern: current `develop` has **no top-level `docs/` directory**
  (the docs tree was removed; docs now live in root `AGENTS.md`/`CLAUDE.md`/
  `DESIGN.md`, `frontend/docs/`, and `api-docs/`). Merging as-is would
  resurrect an orphaned `docs/` tree containing only these three files.

## 4. Relationship to `develop`

- Merge-base: `9bf874e` (2025-12-29, "Merge pull request #88 from
  tridz-dev/attach-tool"). The PR branch is **1256 commits behind** current
  `develop` (`95daa90`).
- Content overlap: none at the git level — the PR only adds files at paths
  that do not exist on `develop`, so a merge is textually clean (GitHub
  confirms MERGEABLE).
- Semantic drift: significant — the plan documents `create_agent_tools()` as
  it existed in December 2025; the tool-loading pipeline (MCP tools,
  `PermissionAwareToolRegistry`, built-in tools) has materially changed since.

## 5. Conflicts, dependencies, and overlapping PRs

- **Git conflicts**: none expected (new files at non-existent paths).
- **Structural conflict**: reintroduces a deleted top-level `docs/` directory,
  contrary to the current repo layout.
- **Overlapping open PRs**:
  - **PR #358** (`feat(backend): Python code execution tool (sandboxed,
    broker-mediated, approval-gated)`) — **strong thematic overlap**. It builds
    a governed, self-hosted code-execution capability for agents (sandboxed
    subprocess, broker RPC, approval primitive, `Execution Profile` DocTypes).
    PR #91's proposal is the hosted alternative (OpenAI Code Interpreter
    containers). A disposition decision should pick or reconcile the two
    strategies rather than land both.
  - **PR #360** (`feat(execution): SSH tool execution with connection
    management and approval routing`) — adjacent execution-capability work.
  - Other docs PRs (#405, #271, #227, #223, #178, #156, #142, #132, #117) —
    same "docs-only plan" pattern, different topics; no content overlap.
- **Findings addressed elsewhere**: none of PR #91's content has been
  implemented elsewhere; the capability remains absent.
- **Dependencies**: implementation would depend on LiteLLM container APIs
  (unverified) and must integrate with `PermissionAwareToolRegistry`.
- **CI status**: failing — "Frappe Linter" and "Server" checks FAIL on the PR
  head; "Vulnerable Dependency Check" passes. Failures are inherited from the
  ~7-month-stale base, not caused by the docs, but block a green merge without
  a rebase.

## 6. Remaining work

- Decide the feature strategy: OpenAI-hosted Code Interpreter containers vs.
  the self-hosted execution model of PR #358 (or a layered combination).
- If kept: verify LiteLLM's container API surface against the pinned version,
  then redesign the integration to go through the current tool system
  (built-in tools / `PermissionAwareToolRegistry`), not direct injection in
  `create_agent_tools()`.
- Rebase/cherry-pick the doc commit onto `develop` and relocate the files to
  an accepted docs location (no orphaned `docs/` tree).
- Trim the example code to match whatever design is actually adopted, or mark
  it clearly as illustrative.
- Refresh CI on the rebased branch.

## 7. Frappe-standard concerns

- Example code reads the API key via `provider_doc.get_password("api_key")` —
  correct pattern, consistent with existing providers.
- Example code mutates `os.environ["OPENAI_API_KEY"]` globally per call —
  inconsistent with the newer `_setup_api_key()` handling in
  `huf/ai/providers/litellm.py` and unsafe under concurrency; would need
  rework.
- The plan's injection point predates `PermissionAwareToolRegistry`; any
  implementation must respect the capability/permission layer (per-tool
  permission checks, `Agent Tool Function` docs) rather than injecting tools
  outside it.
- New tools should follow the established "System Available" built-in tools
  pattern (handlers in `sdk_tools.py`, registered `Agent Tool Function`
  documents) to stay visible and configurable in the Desk UI.

## 8. Risks (security, migration, compatibility, regression)

- **Security**: container create/delete are mutating, cost-bearing external
  operations. Direct injection bypassing the permission registry would give
  every OpenAI agent these tools with no per-agent opt-in or permission gate.
- **Misinformation risk**: merging the docs as-is publishes an integration
  recipe (direct injection into `create_agent_tools`, global env-var key
  setup) that contradicts the current architecture.
- **Compatibility**: unverified LiteLLM container API availability/signatures;
  OpenAI Code Interpreter containers are provider-specific, so the feature is
  inherently non-portable across the 100+ LiteLLM providers HUF supports.
- **Strategic overlap**: risk of duplicating/conflicting with PR #358's
  code-execution strategy.
- **Layout risk**: resurrects the deleted `docs/` top-level directory.
- **Low merge risk**: the PR itself is doc-only; merging or closing has zero
  runtime impact either way.

## 9. Required tests

- No code changes → no unit/integration tests applicable to this PR.
- Verification needed instead:
  - Markdown renders correctly (headings, tables, code fences).
  - If implementation is later pursued from this plan: unit tests for the four
    container functions (mocked LiteLLM), permission-registry integration
    tests (tools absent for non-OpenAI agents and for users without
    capability), and a live smoke test against the OpenAI container API.
  - CI checks (`Frappe Linter`, `Server`) pass on a rebased branch — currently
    failing on the stale base.

## 10. Recommended disposition

**Park (or close) — salvage as a design reference; do not merge as-is.**
Rationale:

- The PR is docs-only with zero runtime value; its implementation recipe is
  architecturally stale (pre-`PermissionAwareToolRegistry`, global env-var key
  handling, orphaned `docs/` location).
- The underlying feature decision — hosted OpenAI Code Interpreter containers
  vs. the self-hosted execution work in PR #358 — is a strategy call that
  should be made once, explicitly, before either approach is documented as the
  plan of record.
- Cheapest path: keep the PR (or a distilled issue) as reference material for
  the container-tools idea; if the feature is later approved, write a fresh
  plan against the current tool system and implement it as built-in tools with
  permission-registry integration.

Alternative (weaker): rebase + relocate the three files and merge them as a
clearly-marked "idea/proposal" doc. Acceptable only if a docs home is
re-established and the doc is re-scoped to the current architecture.

## 11. Atomic subtasks

Dependency graph: S1 → S2 → {S3, S4}; S2 → S5; S3 + S4 → S6; S5 → S6.

| # | Subtask | Type | Difficulty | Risk | Uncertainty |
|---|---------|------|-----------|------|-------------|
| S1 | Decide disposition (park/close vs salvage-and-merge) with maintainer | Decision | Low | Low | Medium — needs owner input |
| S2 | Strategy call: OpenAI-hosted Code Interpreter containers vs PR #358 self-hosted execution (or layered) | Decision | Medium | Medium — commits architecture direction | High — depends on product direction and #358 outcome |
| S3 | Verify LiteLLM container API surface (`create_container` etc., sync+async) against pinned `litellm` range | Research | Low | Low | Medium — docs assert, code unverified |
| S4 | If salvaging docs: cherry-pick `6585896` onto `develop`, relocate files to an accepted docs location, re-scope to current architecture | Docs | Low | Low | Low |
| S5 | If feature approved: fresh implementation plan — built-in tools pattern, `PermissionAwareToolRegistry` integration, per-agent opt-in, provider-scoped API-key handling (no global env mutation) | Design | Medium | Medium | Medium |
| S6 | Re-run CI on any updated branch; confirm green | CI | Low | Low | Low |

## 12. Acceptance criteria (for the eventual resolution)

- [ ] Disposition recorded (parked with pointer, closed with follow-up issue, or superseded by a refreshed doc).
- [ ] No stale integration recipe merged: any merged doc reflects the current tool-loading pipeline (`PermissionAwareToolRegistry`, MCP tools, built-in tools).
- [ ] Documents (if kept) live in a location consistent with the current repo structure (no orphaned top-level `docs/` tree).
- [ ] The hosted-vs-self-hosted code-execution strategy question (vs PR #358) is explicitly decided and cross-referenced.
- [ ] LiteLLM container API availability verified before any implementation task is spawned.
- [ ] CI green on any branch proposed for merge.
- [ ] No runtime code changes introduced by the resolution of this docs PR.
