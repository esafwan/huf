# Intake Dossier — PR #266

> Generated: 2026-07-20 · Worker: w-1784516538-061de1 · Mode: intake (analysis only)

## 1. Identity

| Field | Value |
|:------|:------|
| PR | #266 — "fix: allow portal doc-event trigger lookup" |
| State | OPEN |
| Author | esafwan (Safwan Erooth) |
| Base → Head | `develop` ← `fix/agent-header-stats-alignment` (branch name is misleading; see §8 Risks) |
| Created / Updated | 2026-05-18 / 2026-05-18 (no activity since opening) |
| Commits | 1 — `364dd8b` "fix: allow portal doc-event trigger lookup" |
| Files | 1 — `huf/ai/agent_hooks.py` (+1 / −1) |
| Labels / Reviews / Comments | none / none / none |
| GitHub mergeability | MERGEABLE, mergeStateStatus CLEAN |

## 2. Current Purpose / Implementation

**Purpose (from PR body, treated as data):** HUF registers doc-event hooks globally. When a portal/website Supplier user created or updated a procurement document through the ERPNext portal (RFQ quote submission, Purchase Invoice creation/review), the hook `get_doc_event_agents()` read the `Agent Trigger` DocType via `frappe.get_list`, which applies the *current session user's* permissions. Supplier portal users have no read permission on `Agent Trigger`, so the document action failed with `Insufficient Permission for Agent Trigger` before the portal workflow could complete.

**Implementation:** a one-line change in `huf/ai/agent_hooks.py`, function `get_doc_event_agents()`:

```diff
-    triggers = frappe.get_list(
+    triggers = frappe.get_all(
         "Agent Trigger",
         filters={ "trigger_type": "Doc Event", "disabled": 0, "doc_event": event },
         fields=["name", "agent", "reference_doctype", "doc_event", "condition", "prompt_field"]
     )
```

`frappe.get_all` is Frappe's documented shorthand for `get_list(..., ignore_permissions=True)`, so the hook's trigger lookup bypasses the portal user's permissions. This is the minimal correct fix for the reported failure mode.

## 3. Relevance

- The underlying defect is real and security-sensitive in the *good* direction: the hook must read trigger configuration independent of the triggering user, because doc-event hooks fire for every user including low-privilege portal users.
- However, the fix is **no longer needed as-is**: `develop` already contains a strictly stronger fix for the same defect (see §4 and §5). The PR's standalone value today is effectively zero; merging it would be a functional no-op.

## 4. Diff and Affected Modules

**Diff scope:** single line in `huf/ai/agent_hooks.py::get_doc_event_agents` (the `get_list` → `get_all` swap shown in §2).

**Affected modules / behavior:**

| Area | Effect |
|:-----|:-------|
| `huf/ai/agent_hooks.py` — `get_doc_event_agents()` | Trigger lookup ignores caller permissions |
| Frappe doc-event hooks (`run_hooked_agents`) | Portal users (Supplier, Customer) no longer crash document save/submit when HUF doc-event hooks fire |
| `Agent Trigger` read surface | Read access to trigger rows is broadened to any code path that fires doc events (intended; see §8) |
| Frontend, DocType schemas, hooks.py | untouched |

## 5. Relationship to `develop`

- Merge-base with `develop`: `d2f332f` ("Fix agent header stats alignment", pre-2026-05-18). The PR branch is exactly one commit (`364dd8b`) ahead of the merge-base.
- **`develop` has superseded the fix.** Commit `3b0e7f6` (2026-06-11, "fix: enforce safe permission bypass for agent triggers", landed via PR #297 `fix/agent-hooks-recursion`, merge `a1a73e3`) rewrote the same function to use `frappe.get_all(..., ignore_permissions=True)` **plus** a `frappe.flags.ignore_permissions` bypass around the subsequent `frappe.get_doc("Agent Trigger", ...)` / `frappe.get_doc("Agent", ...)` loads — a superset of PR #266's change that also covers the per-document loads PR #266 did not address.
- The same file on `develop` has since gained further work absent from the PR branch: after-commit deferral of agent enqueue (`692b2f1`), prompt-payload truncation (`c005cb7`), trigger file-attachment OCR (`7e7e970`, `1c39c77`), and recursion prevention (`f57ed0c`).
- Effective diff if merged today: GitHub reports CLEAN/mergeable, and the three-way merge resolves because both sides made the identical `get_list` → `get_all` substitution; the merged result keeps `develop`'s newer implementation. **Net functional change of merging ≈ none.**

## 6. Conflicts and Overlapping PRs

**Textual conflicts:** none (GitHub: MERGEABLE/CLEAN; `git merge-tree` shows both sides touched `huf/ai/agent_hooks.py` but the identical-line change auto-resolves).

**Semantic overlap (supersession):** PR #297 / commit `3b0e7f6` already delivered this fix in stronger form — the primary overlap.

**Other open PRs touching `huf/ai/agent_hooks.py`:**

| PR | What it changes in the file | Overlap with #266's hunk |
|:---|:----------------------------|:-------------------------|
| #403 (audio-service-refactor) | Attachment handling in `run_agent_for_doc`: adds `is_audio` classification and STT transcription alongside OCR | None — different function/region |
| #362 (queue-first-agent-runs) | Final `run_agent_sync(...)` call gains `now=True` | None — different function/region |

No open PR competes with PR #266's specific one-line hunk; the only conflict is that its purpose is already fulfilled on `develop`.

## 7. Remaining Work

- Nothing required from the author; the branch is stale (2 months inactive) and its goal is met on `develop`.
- If the PR is kept open, the only conceivable remaining work would be a rebase producing an empty diff — i.e., confirmation there is nothing left to merge.

## 8. Risks

- **None from closing.** The bug is fixed on `develop` by a stronger change; closing loses nothing.
- **Risk if merged anyway (low but real):** a clean-but-meaningless merge adds history noise; in a worst-case stale-read it could interact with concurrent edits to `get_doc_event_agents` — currently none in flight.
- **Branch-name hazard:** head branch is `fix/agent-header-stats-alignment`, which is unrelated to this fix (that work, `d2f332f`, is the merge-base and already on `develop`). Reusing/merging this branch for anything else risks confusion — another reason to close rather than revive.
- **Security note (informational, applies to `develop` too):** permission-bypassing reads of `Agent Trigger`/`Agent` inside global doc hooks are intentional but worth periodic audit; the bypass must never leak trigger configuration *to* the user — it only gates the hook's internal lookup.

## 9. Required Tests

- No code change is proposed, so no new tests are required for this PR itself.
- Verification already covered by the superseding fix on `develop` (`3b0e7f6`): `python3 -m py_compile huf/ai/agent_hooks.py` passes on the current file (equivalent check the PR author ran).
- If the release process wants explicit regression coverage for the original bug, the test to add (outside this intake's scope) is: *doc-event hook fires as a portal/website user with no `Agent Trigger` read permission → document save succeeds and hook returns `[]` or triggers without raising `Insufficient Permission`.*

## 10. Recommended Disposition

**Close without merge (superseded).**

Rationale: the defect is already fixed on `develop` by commit `3b0e7f6` (PR #297), which implements the same `get_list` → permission-ignoring lookup plus a broader `frappe.flags.ignore_permissions` guard. Merging #266 today yields no functional change; the branch is 2 months stale and misleadingly named. Suggested close comment: "Superseded by #297 (`3b0e7f6`, fix: enforce safe permission bypass for agent triggers) which landed the same fix in stronger form."

## 11. Atomic Subtasks

| # | Subtask | Difficulty | Risk | Uncertainty |
|:--|:--------|:-----------|:-----|:------------|
| 1 | Close PR #266 with a "superseded by #297" comment | Trivial | Low | None |
| 2 | (Optional) Verify on a live bench that a Supplier portal action (RFQ quote submit) succeeds on current `develop` — re-confirming the original bug is gone | Easy | Low | Low — needs a bench with ERPNext portal + a Supplier user |
| 3 | (Optional, follow-up, outside this PR) Add a regression test for doc-event hooks running under a permission-less portal user | Medium | Low | Medium — test harness needs a portal-role user fixture |

## 12. Acceptance Criteria (for disposition)

- [x] PR #266 purpose and diff documented (§2, §4).
- [x] Relationship to `develop` established: superseded by `3b0e7f6` via PR #297 (§5).
- [x] Conflicts/overlaps enumerated: none textual; PRs #403, #362 touch the same file in disjoint regions (§6).
- [x] Recommended disposition stated with rationale: close without merge (§10).
- [x] No repository files modified other than this dossier.
