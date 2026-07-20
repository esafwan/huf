# Decomposition — CD-B-02: Agent Trigger Webhook / App Event / Manual types (half-shipped)

- Source finding: `Tracks/CodeDiscovery/FINDINGS.md` B-02 (GitHub issue tridz-dev/huf#366)
- Glossary context: `Tracks/CodeDiscovery/GLOSSARY.md` §Triggers (Q11, resolved 2026-07-13); F-04 owner statement
- Analysis branch: `task/CD-B-02-decompose` (read-only analysis; no implementation in this task)

## 1. Finding restated

`Agent Trigger.trigger_type` declares five options (`agent_trigger.json:58`):
`Schedule`, `Doc Event`, `Webhook`, `App Event`, `Manual`. Only Schedule and
Doc Event have backend consumers. Webhook, App Event, and Manual have schema
fields and frontend form support but **zero backend invocation paths** — a user
can create and save such a trigger and nothing will ever fire it.

## 2. Per-trigger-type status

### Schedule — WIRED ✅

- Invocation path: `huf/hooks.py:227-230` (`scheduler_events.all`) →
  `huf/ai/agent_scheduler.py:run_scheduled_agents()` → filters
  `trigger_type=Schedule, disabled=0, next_execution<=now` →
  `run_agent_sync()` (`agent_integration.py:632`) → advances
  `last_execution`/`next_execution` (`agent_scheduler.py:38-53`).
- Known gaps (tracked separately, out of B-02 scope): D-02 — runs get no
  `channel_id`/`external_id` identity and ignore `condition`
  (`agent_scheduler.py:16-53`).

### Doc Event — WIRED ✅

- Invocation path: `huf/hooks.py:175-191` (`doc_events["*"]`) →
  `huf/ai/agent_hooks.py:run_hooked_agents()` → cached trigger fetch
  (`get_doc_event_agents`, Redis key `huf:doc_event_agents`) → `safe_eval`
  condition → after-commit enqueue → `run_agent_for_doc()` background worker
  with `channel_id="doc_event"`, per-user/shared conversation identity, and
  OCR of configured file attachments.
- Branch observation: `hooks.py:179` on this branch **does** register
  `after_insert`, so FINDINGS D-01 appears already fixed here. Minor residual
  mismatch: the DocType `doc_event` Select offers `on_cancel` and
  `before_save`/`after_save`/`validate`, but hooks register `before_cancel`
  (not `on_cancel`) — a Doc Event trigger configured for `on_cancel` will
  never fire. Small follow-up, not part of B-02.

### Webhook — HALF-SHIPPED (schema + UI exist, backend missing) ❌

- Exists: `webhook_slug`, `webhook_key` fields (`agent_trigger.json:100-110`),
  frontend form fields marked required
  (`frontend/src/components/agent/TriggerFieldsConfig.tsx:81-98`), type in
  `agent.types.ts:69`.
- Missing: any server-side consumer. Repo-wide grep finds no Python reference
  to `webhook_slug` outside the JSON schema, and no whitelisted endpoint for
  agent-trigger webhooks (only the flow one, below). `AgentTrigger.validate()`
  (`agent_trigger.py:15-22`) enforces required fields only for Doc Event and
  Schedule — a Webhook trigger can be saved with no slug/key at all.
- Intended invocation path (design ratified in Q11/GLOSSARY §Triggers):
  `@frappe.whitelist(allow_guest=True)` endpoint that resolves the trigger by
  slug, validates the key with `hmac.compare_digest` (fail closed), parses the
  request payload into a prompt, and enqueues `run_agent_sync()` with
  `channel_id="webhook"`. The exact pattern is proven in-repo by the flow
  webhook: `huf/ai/flow_api.py:332-418` (`_webhook_key_is_valid` +
  `flow_webhook`).
- Security remark from the finding (still true): `webhook_key` is plain
  `Data`; it should be `Password` (encrypted at rest), matching the Telegram
  precedent.

### App Event — MISSING (schema + UI only, design partially ratified) ❌

- Exists: `app_name`, `event_name` fields (`agent_trigger.json:111-121`),
  frontend fields (`TriggerFieldsConfig.tsx:99-114`). Note `event_name` is
  declared **without** a `depends_on`, so it renders for every trigger type.
- Missing: all backend. No registry of app→event declarations, no dispatch
  code, no consumer of `app_name`/`event_name`/`source_system`/`is_virtual`.
- Design state (GLOSSARY §Triggers + F-04): App Event = "a Webhook Trigger
  pre-mapped to a declared event of a known app — a UX wrapper over raw
  webhooks" (owner, Q11). Two supporting terms are still **🟡 unratified
  inferences**: *Source System* (which external system an event arrives from)
  and *Virtual Trigger* (no own physical endpoint; matches events arriving via
  the source system's shared physical webhook — app-event mappings compose as
  virtual triggers).

### Manual — DECLARED ONLY (no config, no runner) ❌

- Exists: enum value; frontend renders an informational box: "Manual trigger
  can be run from workflows or flows. No configuration required."
  (`TriggerFieldsConfig.tsx:115-126`).
- Missing: no whitelisted "run this trigger" endpoint, no desk-form button,
  no flow-node type that references an Agent Trigger by name (flow `Manual`/
  `Webhook` trigger_types in `flow_engine.py:64` / `flow_api.py:131,405` are
  **Flow Run** concepts, unrelated to Agent Trigger). The frontend's claim
  "run from workflows or flows" is currently not backed by any code.
- Intended invocation path: authenticated (not guest) endpoint
  `run_trigger(trigger_name)` → permission check → `run_agent_sync()` with
  `channel_id="manual"`, run as the session user, conversation identity per
  the agent's `persist_user_history` setting (same pattern as
  `run_agent_for_doc`, `agent_hooks.py:206-216`).

## 3. Subtask breakdown

Difficulty: XS (<½ day) / S (½–1 day) / M (1–3 days). Risk = blast radius if
done wrong. Uncertainty = unknowns remaining after this analysis.

### Webhook trigger (recommend: implement now)

| # | Subtask | Difficulty | Risk | Uncertainty | File scope |
|---|---------|-----------|------|-------------|------------|
| W1 | Whitelisted guest endpoint `agent_trigger_webhook(slug, webhook_key)`: resolve trigger by `webhook_slug`, reject disabled, constant-time key check (fail closed), parse JSON/form payload, build prompt, enqueue `run_agent_sync` | S | High (guest-facing auth surface) — mitigated by copying `flow_api.py:332-418` verbatim pattern | Low | new `huf/ai/agent_trigger_api.py` (or extend `agent_hooks.py`) |
| W2 | Validation: require `webhook_slug` + `webhook_key` when type=Webhook; enforce slug uniqueness across enabled webhook triggers | XS | Low | Low | `huf/huf/doctype/agent_trigger/agent_trigger.py` (`validate`) |
| W3 | Convert `webhook_key` field Data → Password (finding remark; Telegram precedent) | XS | Medium — schema change + existing rows migrate plaintext; verify frontend still reads/writes it | Low | `agent_trigger.json`; check `TriggerModal.tsx`/`agentApi.ts` |
| W4 | Conversation identity: `channel_id="webhook"`, `external_id` per `persist_user_history` (reuse the block in `agent_hooks.py:206-216`) | XS | Low | Low | same file as W1 |
| W5 | Surface the generated webhook URL in the UI (precedent: flow URL in `RightSidebar.tsx:194`) | XS | Low | Low | `TriggerModal.tsx` / `TriggerFieldsConfig.tsx`; optionally `agent_trigger.js` desk form |
| W6 | Tests: key match/mismatch, disabled trigger, missing slug, payload→prompt shape | S | Low | Low | `huf/ai/` test module |

### Manual trigger (recommend: implement now — trivial)

| # | Subtask | Difficulty | Risk | Uncertainty | File scope |
|---|---------|-----------|------|-------------|------------|
| M1 | Whitelisted authenticated `run_trigger(trigger_name)`: permission check (Agent Trigger read + agent use capability), load agent, `run_agent_sync(channel_id="manual")` as session user | XS | Low | Low | same new API module as W1 |
| M2 | "Run now" button on desk form (`agent_trigger.js`) and/or dashboard trigger row, gated to type=Manual | XS | Low | Low | `agent_trigger.js`, `TriggerModal.tsx` / trigger list component |

### App Event trigger (recommend: design-first — do NOT implement yet)

| # | Subtask | Difficulty | Risk | Uncertainty | File scope |
|---|---------|-----------|------|-------------|------------|
| A1 | Ratify the two 🟡 glossary inferences (Source System, Virtual Trigger) with the owner | XS (decision) | — | **High** — blocks everything below | `Tracks/CodeDiscovery/GLOSSARY.md` |
| A2 | Decide where app→event declarations live: new `huf_app_events` app hook (parallel to `huf_tools`), vs Integration Service records, vs `metadata` JSON on the trigger | S (design) | Medium | High | depends on A1; likely `huf/ai/app_seeding/` or new registry module |
| A3 | Implement dispatch: shared physical webhook per source system → match `(app_name, event_name)` against virtual triggers → same run path as W1/W4 | M | Medium | High until A1/A2 settle | W1's endpoint + new matcher; `agent_trigger.json` possibly untouched (fields exist) |

### Cross-cutting (adjacent findings, flag but don't bundle)

- C-02: `status`/`disabled_reason`/`metadata` are never written. W1/M1 should
  at minimum **respect** `disabled`; maintaining the Draft/Active/Disabled/
  Error lifecycle is its own fix candidate (#374) — don't grow B-02 to cover it.
- `event_name` lacks `depends_on` in `agent_trigger.json:117-121` — shows on
  all trigger types; one-line schema fix, safe to fold into W2.
- `on_cancel` offered in the `doc_event` Select but never hooked (see §2).

## 4. Recommendation

**Split the finding: implement Webhook + Manual now; design-first for App Event.**

- **Webhook (W1–W6)** is implementation-ready: the design is owner-ratified
  (Q11), and the exact security-sensitive pattern (guest endpoint, constant-time
  key, fail-closed, payload extraction, background enqueue) already exists in
  `flow_api.py:332-418`. Estimated total effort ~2–3 days including tests.
  The only deliberate decisions: new module vs extending `agent_hooks.py`
  (prefer a new `huf/ai/agent_trigger_api.py` — keeps guest surface separate),
  and sequencing W3's Password migration.
- **Manual (M1–M2)** is a few hours and makes the frontend's existing promise
  ("run from workflows or flows") true for the manual case.
- **App Event (A1–A3)** should NOT be implemented alongside W1–W6: its two
  vocabulary inferences are unratified, and building the shared-endpoint/virtual-
  trigger dispatch before the owner settles Source System semantics risks
  re-work. Land W1 first — App Event's A3 then reuses the webhook run path —
  and ratify A1/A2 in a design pass before writing dispatch code.

## 5. Evidence index

- `huf/huf/doctype/agent_trigger/agent_trigger.json:55-58,99-121,146-156`
- `huf/huf/doctype/agent_trigger/agent_trigger.py:15-22` (validate covers only Doc Event/Schedule)
- `huf/ai/agent_hooks.py` (Doc Event path, conversation identity, lock, enqueue)
- `huf/ai/agent_scheduler.py:16-53` (Schedule path)
- `huf/hooks.py:175-196,227-230` (doc_events + scheduler wiring)
- `huf/ai/flow_api.py:332-418` (ratified webhook pattern to copy)
- `huf/ai/agent_integration.py:632-653` (`run_agent_sync` signature: `channel_id`, `external_id`, `files`)
- `frontend/src/components/agent/TriggerFieldsConfig.tsx:81-126`,
  `frontend/src/components/agent/TriggerModal.tsx:73`,
  `frontend/src/types/agent.types.ts:69`
- `Tracks/CodeDiscovery/GLOSSARY.md:142-168` (Q11 trigger model, 🟡 inferences)
- `Tracks/CodeDiscovery/FINDINGS.md` B-02 (row), C-02, D-01, D-02, F-04
