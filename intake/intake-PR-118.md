# Intake Dossier — PR #118: Agent security model

- Source PR: https://github.com/tridz-dev/huf/pull/118
- Head branch: `dev/agent-security-model-4520` (single commit `fb21114`)
- Base branch: `develop`
- Author: @esafwan (generated via Cursor background agent)
- State: OPEN · Created 2026-02-01 · GitHub mergeable: MERGEABLE · mergeStateStatus: UNSTABLE (CI checks failing)
- Intake date: 2026-07-20

## 1. Current purpose / implementation

PR #118 is a **documentation-only PR**. It adds one new file,
`docs/security/AGENT_SECURITY_MODEL.md` (+704 lines, 0 deletions), containing a
security analysis and improvement plan for the HUF agent system. The document
argues that agents bypass Frappe's authentication boundaries and lays out:

- An analysis of the tool-execution flow (`run_agent_sync` → `AgentManager` →
  tools → `tool_functions.py`) with a per-tool-type permission-check matrix.
- Six identified weaknesses: guest access with full tool capabilities, no
  pre-execution permission validation in CRUD tools, no execution-identity
  binding, tool visibility without permission filtering, MCP tools executing
  without validation, and `allowed_users`/`allowed_roles` fields not enforced.
- A remediation plan in three horizons: immediate fixes (block mutating tools
  for Guest, add `frappe.has_permission` to CRUD tools, bind execution to
  session user), medium-term (execution identity concept, permission-aware tool
  registry, three-layer guardrails), and long-term (execution-identity
  architecture, enhanced Agent Tool Function model), plus a security checklist
  and phased migration path.

There is **no code change** in this PR — it is an analysis/design document only.

## 2. Relevance (accuracy against current `develop`)

The document's analysis sections are **largely stale**. Spot-checking its key
claims against current `develop` (`95daa90`):

| Doc claim | Status on `develop` |
|---|---|
| CRUD tools (`create_document`, `update_document`, `delete_document`, `submit`, `cancel`) have no permission checks | **Stale** — all now call `frappe.has_permission` (`huf/ai/tool_functions.py:48,104,184,242,263`) |
| Mutating tools usable by Guest users | **Stale** — Guest guard exists in `huf/ai/sdk_tools.py:57-68` ("Guest users cannot use {tool_type} tools") plus `allowed_for_guest` gating |
| `allowed_users`/`allowed_roles` not enforced | **Stale** — enforced at `huf/ai/agent_integration.py:298-312` and `huf/huf/doctype/agent/agent.py:413-417` |
| `run_agent_sync` is `allow_guest=True` with only an entry-point guest check | **Still accurate** (`huf/ai/agent_integration.py:631,665`) |
| MCP tools execute without permission validation | **Partially accurate** — MCP execution remains thin on permission checks |
| No execution-identity concept | **Partially stale** — a capability RBAC layer (`huf/permissions.py`, `HufRole`/`HufUserRole`, `has_capability`) now exists and is wired into agent/chat APIs, though it is not the document's proposed "execution identity" model |

In short: most of the "Immediate Fixes" the document proposes appear to have
been implemented independently since February 2026. Its residual value is the
medium/long-term design ideas (execution identity, permission-aware tool
registry) and the security checklist.

## 3. Diff and affected modules

- Files changed: 1 — `docs/security/AGENT_SECURITY_MODEL.md` (new, 704 lines).
- Affected modules: none at runtime. Documentation only; no Python, DocType,
  frontend, config, or CI impact.
- Placement concern: current `develop` has **no `docs/` directory at all** —
  the entire docs tree (Nextra site, `docs/security/`, etc.) was removed.
  Merging as-is would resurrect `docs/` containing a single orphaned file with
  no surrounding structure, index, or navigation.

## 4. Relationship to `develop`

- Merge-base: `c48de78` (2026-01-29, "Merge pull request #115"). The PR branch
  is ~**1100 commits behind** current `develop` (`95daa90`).
- Content overlap: trivially none — the PR only adds one new file at a path
  that does not exist on `develop`, so a git-level merge is clean (GitHub
  confirms MERGEABLE).
- Semantic drift: significant — the document describes the codebase as of
  end-January 2026; the security posture it analyzes has materially changed.

## 5. Conflicts and overlapping PRs

- **Git conflicts**: none expected (new file at a non-existent path).
- **Structural conflict**: reintroduces the deleted `docs/` tree (one file
  only), which fights the repo's current documentation layout (root
  `AGENTS.md`/`CLAUDE.md`/`DESIGN.md`, `frontend/docs/`, `api-docs/`).
- **Overlapping open PRs** (from ~70 open PRs against `develop`): none touch
  `docs/security/` or propose the same security-model document. Thematically
  adjacent work exists in:
  - PR #346 (`feat: Add granular capability model for Data feature permissions`) — capability permissions.
  - PR #397 (flow engine permissions/approval routing) — permission enforcement in flows.
  - PR #405 (`docs: MessageAudit`) and other docs PRs (#271, #227, #223, #178, #156, #142, #132, #117) — same "single doc file" pattern but different topics; no content overlap.
- **CI status**: failing — "Frappe Linter" and "Server" checks FAIL on the PR
  head; "Vulnerable Dependency Check" passes. Failures are almost certainly
  inherited from the stale January base, not caused by the doc itself, but they
  block a green merge without a rebase.

## 6. Remaining work

- Decide the PR's fate (see §9): the content needs either a rewrite against
  current code or retirement.
- If kept: rebase onto current `develop` (or cherry-pick the single commit),
  relocate the file to an accepted docs location, update the analysis tables to
  reflect implemented fixes, and strip or re-scope the "Immediate Fixes"
  sections to only what is still missing (MCP validation, guest entry-point
  model, execution identity).
- Refresh CI by re-running checks on the rebased branch.

## 7. Risks

- **Misinformation risk**: merging the document as-is would publish a security
  analysis whose "vulnerability" claims are mostly already fixed — misleading
  for future audits and for anyone prioritizing work from it.
- **Layout risk**: resurrects a deleted `docs/` top-level directory contrary to
  the current repo structure.
- **Maintenance risk**: an unmaintained point-in-time analysis dated
  "February 2026" with no owner; likely to rot further.
- **Low merge risk**: the PR itself is doc-only; merging or closing it has zero
  runtime impact either way.
- **Value-at-risk**: the medium/long-term ideas (execution identity, MCP
  permission validation, permission-aware tool registry) are still unimplemented
  and would be lost if the PR is closed without capturing them.

## 8. Required tests

- No code changes → no unit/integration tests applicable.
- Verification needed instead:
  - Markdown renders correctly (headings, tables, code fences).
  - Every code reference in the document (file paths, line numbers) is
    re-validated against current `develop` if the doc is kept.
  - CI checks (`Frappe Linter`, `Server`) pass on a rebased branch — currently
    failing on the stale base.

## 9. Recommended disposition

**Close / supersede — salvage the still-valid parts into a fresh, scoped
follow-up.** Rationale:

- The PR's premise (six unaddressed critical vulnerabilities) no longer holds;
  ~4 of 6 weaknesses are fixed on `develop` and the capability RBAC layer
  partially covers a fifth.
- The branch is ~1100 commits behind with red CI; a rebase yields a single doc
  file that still needs a content rewrite and a new home (the `docs/` tree no
  longer exists), so merging the PR as-is adds negative value.
- Cheapest path to the real value: open a new issue/PR that (a) audits the
  residual gaps — MCP tool permission validation, `allow_guest=True` entry
  model, execution-identity design — and (b) lands a short, current security
  model note in an existing location (e.g. `AGENTS.md` security section or
  `frontend/docs/`), rather than merging this 704-line stale analysis.

Alternative (weaker): rebase + rewrite the document in place and relocate it.
Acceptable only if a docs home is re-established.

## 10. Atomic subtasks

| # | Subtask | Difficulty | Risk | Uncertainty |
|---|---------|-----------|------|-------------|
| 1 | Verify each remaining claim in the doc against `develop` (full pass, all 6 weaknesses + checklist items) | Low | Low | Low — partially done in this intake |
| 2 | Decide disposition (close vs rewrite) with maintainer | Low | Low | Medium — needs owner input |
| 3 | If rewriting: rebase/cherry-pick `fb21114` onto `develop` | Low | Low | Low |
| 4 | If rewriting: choose doc location consistent with current repo layout | Low | Low | Medium — no established `docs/` home |
| 5 | If rewriting: update analysis tables; remove implemented fixes; keep MCP/guest/execution-identity gaps | Medium | Medium (must not reintroduce stale claims) | Medium — MCP and guest paths need deeper audit |
| 6 | If closing: file follow-up issue capturing residual gaps (MCP validation, `allow_guest=True` entry, execution identity) | Low | Low | Low |
| 7 | Re-run CI on any updated branch; confirm green | Low | Low | Low |

## 11. Acceptance criteria (for the eventual resolution)

- [ ] Disposition recorded (closed with pointer to follow-up, or superseded by a rewritten doc PR).
- [ ] No stale security claims merged: every vulnerability statement in any merged document verified against current `develop`.
- [ ] Document (if kept) lives in a location consistent with the current repo structure (no orphaned `docs/` tree).
- [ ] Residual gaps (MCP tool permission validation, guest entry-point model, execution-identity design) tracked in a follow-up issue regardless of disposition.
- [ ] CI green on any branch proposed for merge.
- [ ] No runtime code changes introduced by the resolution of this docs PR.
