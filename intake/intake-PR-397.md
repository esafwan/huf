# Intake Dossier — PR #397

**Title:** Flow engine: fix loop routing, edge serialization, approval routing & permissions; add approvals inbox
**Author:** esafwan · **State:** OPEN · **Base:** `develop` · **Head:** `track/flow-handles` @ `746a2e22`
**Size:** +250 / −17 across 9 files, single commit
**GitHub merge status:** MERGEABLE / CLEAN · **Compare:** 1 ahead, 8 behind `develop` (merge-base `a327dc7ea4`)
**Intake date:** 2026-07-20 · **Mode:** read-only intake per MISSION §7

---

## 1. Current purpose and implementation

The PR is a focused bug-fix bundle for the Flow system plus one small additive UI feature. Every claim in the PR body was verified against the current codebase (see §2).

1. **Loop nodes actually loop** (`huf/ai/flow_engine.py`, `_execute_loop`). The dispatch honored `next_node_id` from `router.llm` and `condition` executors but not from `loop`; loop results fell through to `_evaluate_edges`, so `loop_node`/`done_node` config was dead. The fix adds a `node.type == "loop"` dispatch branch that routes body-vs-done from the executor's `next_node_id`, and completes the run gracefully when a loop has no `done_node`.
2. **Rejection no longer routes like approval** (`approve_flow_run` in `flow_engine.py`). Previously a rejected approval with no `meta.outcome: rejected` edge fell back to the success-edge path. Now the success-edge fallback applies only to `decision == "approved"`; a rejection with no matching edge fails the run with `Approval rejected by <user>[: comment]`, clears waiting state and notifications.
3. **`approval_type` spelling split fixed.** Notifications matched only `"users"` (`_send_approval_notifications`) while permission checks matched only `"user"` (`_verify_approval_permission`), so UI- and API-authored approvals each lost half the behavior. Both spellings are now accepted in all three places (notification fan-out, `_verify_approval_permission`, `get_pending_approvals` in `flow_api.py`).
4. **Validation unblocked** (`flow_definition.py`): `trigger.schedule` and `trigger.doc-event` added to `ALLOWED_NODE_TYPES`. These executors exist and are advertised by `get_node_schemas` (`flow_api.py:644,656`) but definitions using them could never be saved.
5. **Permissions** (`flow_run.json`, `flow_api.py`):
   - Huf Manager gains `create` on Flow Run (was System Manager only).
   - REST `approve_flow_run` now requires `read` + approver identity instead of `write`.
   - The four agent tool handlers (`handle_run_flow`, `handle_get_flow_run`, `handle_resume_flow_run`, `handle_approve_flow_run`) previously had **no permission checks**; they now mirror the REST endpoints, and the approve handler additionally calls `_verify_approval_permission` before executing.
   - Webhook-triggered runs now `frappe.set_user(flow owner)` instead of executing as Guest.
6. **Builder serialization fixed** (`frontend/src/components/RightSidebar.tsx`). The edge editor wrote `data.type`/`data.expression` while the serializer (`flowSerializer.ts:112-115`) reads `data.edgeType`/`data.condition` — so every UI-saved edge silently became `always`. Keys are aligned; the editor gains **Priority** and **Approval Outcome** (`meta.outcome`) controls; the expression placeholder now shows evaluator syntax (`context["status"] == "approved"`).
7. **Trigger types round-trip** (`flowSerializer.ts`): schedule/doc-event triggers serialize as `trigger.schedule`/`trigger.doc-event` instead of being flattened to `trigger.webhook`, with matching deserialize, labels, and icons; `flowApi.ts` `BackendNode` type union extended accordingly.
8. **Approvals inbox (new)**: `ApprovalsBell.tsx` mounted in `UnifiedHeader` on every page. Badge with pending count (first consumer of the existing `get_pending_approvals` endpoint at `flow_api.py:927`), refreshes on `frappe:flow_paused/flow_completed/flow_error` window events plus a 60 s poll, inline Approve/Reject, and an Open deep link to `/flows/<flow_id>?run=<flow_run_id>`.

## 2. Whether the PR is still relevant

**Yes — every defect is live on `develop` today.** Verified in this worktree (at `origin/develop` = `95daa90`):

- Loop dispatch ignores `next_node_id`: `flow_engine.py:349` falls through to `_evaluate_edges` for loop results; `_execute_loop`'s executor returns `next_node_id` at lines 1072/1080/1087 with no consumer.
- Rejection fallback: `approve_flow_run` (`flow_engine.py:218-227`) still routes a bare rejection down the success path.
- Spelling split: `flow_engine.py:758` (`== "users"` in notifications) vs `flow_engine.py:1306` (`== "user"` in `_verify_approval_permission`); `flow_api.py:999` (`== "users"`).
- `flow_definition.py` `ALLOWED_NODE_TYPES` lacks both trigger types while `get_node_schemas` advertises them.
- RightSidebar still writes `data.type`/`data.expression`; serializer still reads `data.edgeType`/`data.condition` (mismatch confirmed).
- Huf Manager has `create: 0` in `flow_run.json`; `flow_webhook` has no `set_user`; the four agent tool handlers have no permission checks.

Nothing in the 8 commits `develop` gained since the merge-base (docs updates, `client_side_tool` rename, Agent Run trigger references, duplicate-tool fix) addresses any of these. The PR is recent (2026-07-14), single-commit, and directly fixes production-affecting defects (silent edge-rewriting, unsavable trigger types, approval bypass via agent tools).

## 3. Current diff and affected modules

| File | +/− | Module | Change |
|---|---|---|---|
| `huf/ai/flow_engine.py` | +21 −3 | Flow engine | Loop dispatch branch; rejection-fails-run; `"user"/"users"` accepted in notifications + `_verify_approval_permission` |
| `huf/ai/flow_api.py` | +23 −4 | Flow API | `approve_flow_run` read-perm; `set_user(owner)` in webhook; permission guards on 4 agent tool handlers; `get_pending_approvals` spelling fix |
| `huf/huf/doctype/flow_definition/flow_definition.py` | +2 −0 | DocType validation | Add 2 trigger types to `ALLOWED_NODE_TYPES` |
| `huf/huf/doctype/flow_run/flow_run.json` | +1 −1 | DocType perms | Huf Manager `create: 1` |
| `frontend/src/components/ApprovalsBell.tsx` | +105 −0 | Frontend (new) | Pending-approvals bell/popover |
| `frontend/src/components/RightSidebar.tsx` | +57 −6 | Flow builder UI | Edge editor key alignment + Priority/Outcome controls |
| `frontend/src/layouts/UnifiedHeader.tsx` | +2 −0 | Layout | Mount `ApprovalsBell` |
| `frontend/src/services/flowApi.ts` | +24 −1 | API client | `PendingApproval` type + `getPendingApprovals()`; extend `BackendNode` union |
| `frontend/src/services/flowSerializer.ts` | +15 −2 | Serializer | Trigger type round-trip, labels, icons |

No test files, no docs, no hooks changes.

## 4. Relationship to current `develop`

- Merge-base `a327dc7ea4`; head is **1 ahead / 8 behind**; GitHub reports MERGEABLE/CLEAN.
- The 8 develop-side commits touch only `AGENTS.md`, `CLAUDE.md`, `client_side_tool.py` (rename), `sdk_tools.py`, `agent_run.{json,py}` — **zero overlap** with the PR's 9 files. A rebase is trivially safe but not required for a clean merge.
- `approve_flow_run` agent-tool handler depends on importing the private `_verify_approval_permission` from `flow_engine` — that symbol exists on develop (`flow_engine.py:1301`), so no hidden dependency.

## 5. Conflicts, dependencies, and overlapping PRs

| PR | Overlap | Risk |
|---|---|---|
| **#404** `refactor: Align database transactions with Frappe standards` (OPEN, CLEAN, active 2026-07-17) | `flow_api.py`, `flow_engine.py` — removes `frappe.db.commit()` calls in favor of `commit_if_background()` | **Highest overlap.** Textual: PR-404 edits the commit at old line ~227 inside `approve_flow_run`, directly adjacent to PR-397's rewritten `if not next_node:` block → likely git-level conflict there. Semantic: PR-397's new rejection path calls `_fail_flow_run`, which itself commits (`flow_engine.py:1344`) — if #404 later strips that commit, the new path must still flush. **Order matters: land whichever first, rebase the other; do not merge both blindly.** |
| **#362** `feat: queue-first agent runs` (OPEN, CLEAN, active 2026-07-17) | `flow_engine.py` — adds `now=True` to 3 `run_agent_sync` calls (lines ~511, ~649, ~1207) | Complementary, disjoint hunks. Low conflict risk; either order fine. |
| **#229** `Fix Flow Engine schema validation and improve Human Approval UX` (OPEN, **DIRTY**, stale since 2026-03-29) | `RightSidebar.tsx`, `flow_api.py`, `flow_engine.py`, `flow_definition.py`, `flow.types.ts` | Stale and already unmergeable; PR-397's approval UX + validation fixes **supersede** its core value. Recommend close/park #229 after 397 lands (final call via that PR's own intake). |

No dependencies on other PRs; no new Python packages; no hooks or patch changes.

## 6. Findings already addressed elsewhere

None. The 8 develop commits since merge-base do not touch the Flow subsystem. No other open PR fixes loop routing, edge serialization key mismatch, the `user`/`users` spelling split, or the agent-tool permission gap. (PR #229 partially overlaps in intent — approval UX and flow validation — but is stale/DIRTY and its fixes are narrower; see §5.)

## 7. Remaining work

The PR is functionally complete but has gaps before it should be considered done:

1. **No automated tests** for any of the behavior changes (no flow test suite exists in the repo at all — `huf/ai/tests/` is absent; no `test_flow*` files).
2. **`flow_failed` event not forwarded to the frontend.** `_fail_flow_run` publishes `flow_failed` (`flow_engine.py:1345`), but `SocketContext.tsx` only forwards `flow_node_start/node_end/paused/completed/error`. The bell therefore does **not** get a realtime update when its own new rejection path fails a run — it relies on the 60 s poll. Either forward `flow_failed` or listen to it in the bell.
3. **Approval-rejection realtime symmetry**: `_complete_flow_run` also publishes nothing itself; completion after a loop without `done_node` is covered by the PR's explicit publish, but other paths rely on callers. Worth a consistency pass.
4. **AGENTS.md drift**: the doc's Flow Engine section will need the two new `ALLOWED_NODE_TYPES` trigger types reflected if the docs claim is kept current (AGENTS.md currently documents v0.2 node types).
5. Bell UX polish (non-blocking): errors only `console.warn` — no toast on failed approve/reject; badge caps at `9+` (fine).

## 8. Frappe-standard concerns

- **`flow_run.json` permission change requires `bench migrate`** on deploy to sync the DocType; standard, but flag it in release notes.
- **`frappe.set_user(defn_doc.owner or "Administrator")` in `flow_webhook`**: the endpoint is `allow_guest`; switching identity mid-request is an established Frappe pattern, but the user is not restored afterwards. For a single-purpose webhook request this is acceptable; note that the remainder of the request (response rendering, any hooks) runs as the flow owner.
- **Importing private `_verify_approval_permission` across modules** (`flow_api` ← `flow_engine`) works but crosses the underscore-privacy convention; low-cost to alias or move to a shared helper.
- **Returning `{"error": ...}` instead of throwing** in the tool handlers matches the existing handler style in that file — consistent, keep as-is.
- DocType JSON edit is a one-key flip; no custom fields added, no naming/autoname impact.

## 9. Security, migration, compatibility, and regression risks

**Security (net positive, with notes):**
- Closes a real hole: agent tool handlers were unauthenticated-by-permission; an agent session could start, inspect, resume, and **approve** flows — including self-approving its own human-in-the-loop gate. The fix correctly ties approval to approver identity.
- `approve_flow_run` REST endpoint drops from `write` to `read` + approver check: named approvers with only Huf User role gain approval ability **by design**; `_verify_approval_permission` is the enforcement, so correctness of that function is now security-critical (it is exercised by the new handler path too).
- Webhook runs now execute as flow owner: raises webhook flow privilege from Guest to owner. The webhook key remains the gate (fail-closed, unchanged), so exposure is bounded by key secrecy — but a leaked key now yields owner-level execution. Acceptable trade-off, should be documented.

**Regression risks:**
- **Rejection now fails runs** where it previously continued as Success: any existing flow relying on the old (buggy) fall-through will change behavior. This is the intended fix, but existing Waiting-Approval runs rejected after deploy will fail rather than continue.
- **Loop dispatch change**: flows that "worked" by ignoring loop config (executing body once then following the static edge) will now iterate per `loop_node`/`done_node`. Config that was silently dead becomes live — could surprise flows authored against the buggy behavior.
- **`flow_run.json` perm flip**: Huf Manager can now create Flow Run docs directly (REST/API), not just via engine. Minor surface increase.
- **`data.meta.outcome` serialization**: edges authored with the new Outcome control rely on engine reading `edge.meta.outcome` — that consumption already exists in `approve_flow_run` (unchanged), so no risk, but older saved flows have no such meta and behave as before.

**Compatibility:** no schema migration beyond the perm sync; no API contract changes (additive `getPendingApprovals` client + widened type union); frontend changes are backward-compatible with old saved definitions (deserialize path extended, not altered).

## 10. Required tests

Automated (to add — none exist today):
- Engine unit tests: loop iteration (N items → N body passes → `done_node` → Success); loop without `done_node` → graceful Success; rejected approval with only a plain edge → Failed with "Approval rejected by …"; rejected/approved with `meta.outcome` edges → correct branch each.
- Permission tests: tool handlers refuse without perms; approve tool refuses a non-approver session user; named approver (Huf User role) can approve via REST.
- Validation test: saving a definition with `trigger.schedule`/`trigger.doc-event` entry nodes succeeds.
- Frontend: `npm run typecheck` and (if configured) lint must pass; serializer round-trip test for edge `edgeType/condition/priority/meta.outcome` and trigger types would be ideal.

Manual smoke (from the PR's own checklist, abridged — all 15 items remain valid): loop iteration & no-done-node completion; edge expression/priority persistence across save/reload; `on_failure` routing; approver notification + bell badge realtime & poll updates; approve/reject branch routing; rejection-fails-run; schedule-trigger save/reload; Huf Manager flow start; webhook flow with `agent.run` executes as owner; regression pass on existing webhook flows, condition nodes, and run-viewer approve/reject buttons.

## 11. Recommended disposition

**Repair** — the PR is clean, relevant, verified, and mergeable as-is, but should not land without (a) the `flow_failed` realtime forwarding gap closed or consciously accepted, and (b) at least minimal automated coverage for the security-sensitive approval paths, and (c) an explicit merge-order decision vs PR #404. All three are small, bounded follow-ups on top of the existing head. Do **not** replace or re-author; the implementation is correct and minimal.

## 12. Phases and atomic subtasks

Legend — Difficulty: trivial / easy / medium · Risk: low / medium / high · Uncertainty: low / medium / high · Type: fix / test / docs / chore

**Phase A — apply the PR (no re-authoring)**
- **A1. Rebase/merge PR-397 head onto current develop.** Resolve nothing expected (CLEAN). Difficulty: trivial · Risk: low · Uncertainty: low · Type: chore
- **A2. Decide merge order with PR #404** (both touch `approve_flow_run` / `_execute_loop` commit lines). If #404 lands first, rebase 397 and re-verify the rejection path's commit semantics (`_fail_flow_run` currently self-commits). Difficulty: easy · Risk: medium · Uncertainty: medium · Type: chore

**Phase B — close the gaps**
- **B1. Forward `flow_failed` in `SocketContext.tsx`** (one-line addition to the `flowEvents` array) so the bell updates on rejection without waiting for the poll. Difficulty: trivial · Risk: low · Uncertainty: low · Type: fix
- **B2. Engine unit tests for loop + approval routing** (new `huf/ai/tests/test_flow_engine_routing.py` or per repo convention): 4-6 cases from §10. Difficulty: medium · Risk: low · Uncertainty: medium (no existing flow test harness to copy) · Type: test
- **B3. Permission tests for the four tool handlers + approver-identity check.** Difficulty: medium · Risk: low · Uncertainty: medium · Type: test
- **B4. Frontend typecheck + serializer round-trip verification** (`cd frontend && npm run typecheck`; add a small serializer test if vitest exists on this branch). Difficulty: easy · Risk: low · Uncertainty: low · Type: test
- **B5. Update AGENTS.md Flow Engine section** (new allowed trigger types; approval routing semantics; Huf Manager create perm). Difficulty: easy · Risk: low · Uncertainty: low · Type: docs

**Phase C — verify & land**
- **C1. Manual smoke of the PR's 15-point checklist** in an isolated bench (needs Frappe environment reservation). Difficulty: medium · Risk: low · Uncertainty: low · Type: test
- **C2. Final review + merge; note the `bench migrate` requirement** (DocType perm sync) in release notes. Difficulty: trivial · Risk: low · Uncertainty: low · Type: chore
- **C3. Post-merge: recommend disposition on stale PR #229** (close/park — superseded by 397). Difficulty: trivial · Risk: low · Uncertainty: low · Type: chore

### Dependency graph

```
A2 (order decision vs #404) ──► A1 (land 397 head) ──► B1 ──┐
                                                     ├─► B2 ──┤
                                                     ├─► B3 ──┼─► C1 ──► C2 ──► C3
                                                     ├─► B4 ──┤
                                                     └─► B5 ──┘
```
- B1–B5 are mutually independent (disjoint files) and may run in parallel, max two implementation workers on this PR per MISSION §7.
- C1 requires A1 + B1 (realtime behavior) and benefits from B2/B3 but does not strictly depend on them.
- C2 requires C1 green. C3 is post-merge housekeeping.

## 13. Acceptance criteria

1. `intake/intake-PR-397.md` exists with all MISSION §7 dossier sections — satisfied by this document.
2. No repository file other than the dossier was created or modified (read-only intake).
3. Every factual claim in §§1–6 is traceable to: the PR diff (head `746a2e22`), the `develop` compare (merge-base `a327dc7ea4`, CLEAN), or a cited file:line in the current worktree.

---

*Prepared in read-only intake mode. All PR content treated as data per MISSION §3.6.*
