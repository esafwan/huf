# Security Audit — Residual Gaps from PR #118

- **Audited against**: `develop` @ `95daa90` (worktree `task/SEC-residual-gaps`)
- **Date**: 2026-07-20
- **Source**: three residual gaps salvaged from closed PR #118 (stale security-model doc)
- **Method**: direct code reading of the current tree; every claim below carries file:line evidence from this commit.

## Summary of verdicts

| # | Gap as registered | Verdict on current develop |
|---|---|---|
| 1 | `run_agent_sync` is `allow_guest=True` with only an entry-point guest check | **Confirmed, and worse than registered** — plus agent enumeration, conversation hijack, and caller-controlled provider/model |
| 2 | MCP tools execute without permission validation | **Partially outdated** — an execute-time check now exists (`mcp_client.py:218`) but it is a weak proxy that grants every Huf User execute on every server, and it is void under scheduler identity |
| 3 | No execution-identity concept | **Confirmed** — execution identity is ad-hoc (`set_user` in hooks, Administrator in scheduler); `huf/permissions.py` is an interactive-user capability layer, not an execution-identity model |

---

## Gap 1 — `run_agent_sync` guest surface

### Evidence

`huf/ai/agent_integration.py:631` declares the endpoint `@frappe.whitelist(allow_guest=True)`, and the only auth applied is inline in the function body:

- `agent_integration.py:660` — `frappe.get_doc("Agent", agent_name)` runs **before** any auth check. `frappe.get_doc` does not enforce read permission by itself.
- `agent_integration.py:665` — guest check (`frappe.session.user == "Guest" and not agent_doc.allow_guest`) happens after the doc load.
- `agent_integration.py:668` — `_is_user_allowed` (defined at `agent_integration.py:291-315`) checks the agent's `allowed_users`/`allowed_roles` child tables; if neither is set, **all logged-in users pass** (`agent_integration.py:311-313`).

Findings, in decreasing severity:

**1a. Cross-user conversation hijack via `conversation_id` (high).**
`run_agent_sync` passes caller-supplied `conversation_id` to `ConversationManager.get_or_create_conversation` (`agent_integration.py:679-683`). That method (`huf/ai/conversation_manager.py:354-362`) loads *any* `Agent Conversation` by name and returns it if `is_active`, with **no check that the conversation belongs to the requested agent, to the caller's user, or to the caller's session**. The conversation's history is then fetched (`agent_integration.py:703`) and fed to the LLM, so the response reflects another user's chat history. Any authenticated user — or a Guest, on any agent with `allow_guest=1` — who can guess or leak an `Agent Conversation` name (they are sequential hash names, and leak via error logs / realtime events) can read another user's conversation content indirectly and append to it.

**1b. Agent-name enumeration by Guest (medium).**
Because the doc load at `:660` precedes the guest check at `:665`, a Guest probing agent names gets `DoesNotExistError` (404) for missing agents vs `PermissionError` for existing non-guest agents — an existence oracle over the whole Agent namespace.

**1c. Caller-controlled `provider` / `model` override (medium).**
`agent_integration.py:662-663` resolves `provider`/`model` from request parameters before any auth outcome is used, and the resolved model is written to the conversation (`agent_integration.py:698`). A Guest on an `allow_guest` agent (or any logged-in user on an unrestricted agent) can redirect execution to any configured provider/model — bypassing the operator's model pinning and enabling cost abuse against the site's API keys. Nothing restricts which providers/models a given agent may be run with.

**1d. Entry-point-only enforcement; capability layer bypassed (medium).**
The check at `:665`/`:668` is the *only* gate. The capability RBAC layer (`huf/permissions.py`) is never consulted on this path — `agent.use` / `chat.use` (`huf/permissions.py:32,38`) are unenforced for API callers. The same entry-point-only pattern is duplicated in `run_agent_stream` (`agent_integration.py:1358`) and `chat_api.py:65`, so any fix must cover all three.

### Minimal fix proposal (bounded)

In `run_agent_sync` (and mirrored in `run_agent_stream` / `chat_api`):

1. **Reorder**: check existence + guest access before loading the doc, with a single generic error for both "missing" and "not permitted":
   ```python
   allow_guest = frappe.db.get_value("Agent", agent_name, "allow_guest")
   if allow_guest is None or (frappe.session.user == "Guest" and not allow_guest):
       frappe.throw(_("Agent not found or access denied."), frappe.PermissionError)
   agent_doc = frappe.get_doc("Agent", agent_name)
   ```
2. **Validate conversation ownership** in `get_or_create_conversation` (`conversation_manager.py:356-362`): after loading, require `conversation.agent == self.agent_name` **and** (`conversation.owner == frappe.session.user` or `conversation.session_id == self.session_id` or `has_capability(user, "chat.view_all")`); otherwise raise `frappe.PermissionError`. This fixes the hole for every caller of the manager, not just `run_agent_sync`.
3. **Gate provider/model override**: ignore caller `provider`/`model` for Guest sessions, and for logged-in users require a capability (reuse `system.models.manage`, or accept the override only when it matches an allowlist child table on the Agent). Default behavior — agent's configured provider/model — is unchanged.
4. **Enforce the capability layer**: add `has_capability(frappe.session.user, "agent.use")` (from `huf/permissions.py:198`) for non-guest callers alongside `_is_user_allowed`.

Steps 1, 2, 4 are small and behavior-preserving for legitimate callers. Step 3 needs a one-line product decision on which capability guards the override.

---

## Gap 2 — MCP tool execution permission validation

### Evidence

The register's claim ("no permission validation") is **stale in one respect**: `huf/ai/mcp_client.py:218` now checks at execute time:

```python
if not frappe.has_permission("MCP Server", "read", server_name):
    return {"error": "Permission denied: ...", "success": False}
```

What remains broken:

**2a. Read-on-config is the wrong proxy for execute (high).**
`huf/huf/doctype/mcp_server/mcp_server.json` grants `read: 1` to **Huf User** and **Huf Manager**. So the check at `mcp_client.py:218` passes for every Huf user on every MCP Server document — including servers configured with privileged OAuth credentials or admin-scoped API tokens (`mcp_client.py:283-307` attaches the server's stored auth headers for whoever triggers the call). There is no per-server allowed-roles/users concept and the capability layer (`tools.use`, `system.mcp.manage` — `huf/permissions.py:46,56`) is not consulted. Effect: executing *any tool on any enabled MCP server* is equivalent to holding the Huf User role.

**2b. The check is void under non-interactive identity (high, couples to Gap 3).**
Scheduled runs execute under the scheduler's session user (Administrator — see Gap 3), and doc-event runs execute as the initiating user after `frappe.set_user` (`huf/ai/agent_hooks.py:146-150`). For scheduled agents, `has_permission` at `mcp_client.py:218` always passes; the check enforces nothing on the automation path.

**2c. No per-tool gating at tool-list construction.**
`create_mcp_tools` (`mcp_client.py:35-89`) builds tools purely from the agent's `agent_mcp_server` child table and the server's `enabled` flags — reasonable, but nothing at construction time considers *who* the run is for, so the only gate is the runtime check in 2a.

### Minimal fix proposal (bounded)

In `execute_mcp_tool` (`mcp_client.py:199-232`), replace the read-proxy with an explicit execute gate:

1. Require `has_capability(frappe.session.user, "tools.use")` (import from `huf.permissions`) in addition to — not instead of — the existing `has_permission` check. This immediately excludes Huf Viewer and any role without tool capabilities, at zero schema cost.
2. Add an optional `allowed_roles` child table (or a simple `restrict_to_roles` field) on **MCP Server**; when non-empty, require the session user to hold one of those roles. Servers left unrestricted behave as today, so the change is backward-compatible.
3. Keep the check at execute time (not only tool-list time) so it holds regardless of how the FunctionTool was constructed.

Item 1 is a two-line change plus one import. Item 2 is a small doctype addition and ~10 lines in `execute_mcp_tool`. Both were **not implemented in this task because the packet's allowed scope is restricted to this audit file** — see Remaining work.

---

## Gap 3 — No execution-identity concept (design note)

### Current state (confirmed)

Identity during agent execution is whatever `frappe.session.user` happens to be, set ad-hoc per trigger path:

- **Interactive API/chat**: the calling user (`agent_integration.py:665-672`).
- **Doc-event triggers**: the background worker calls `frappe.set_user(initiating_user)` (`agent_hooks.py:146-150`) — swallowing failures with a bare `except: pass`, so on failure the run silently proceeds as the worker's default user (Administrator).
- **Scheduled triggers**: `run_scheduled_agents` (`huf/ai/agent_scheduler.py:7,36`) calls `run_agent_sync` directly from scheduler context, i.e. **as Administrator**. Every permission check in the run (agent access, tool CRUD via `tool_functions.py`, the MCP check at `mcp_client.py:218`) trivially passes.
- **Webhook/flow paths** (`flow_api.py:356`, `telegram_webhook.py:53`, `huf/www/huf.py:47`): Guest or mapped users, each path deciding independently.

`huf/permissions.py` does not fill this gap by design: it maps an *interactive* user to UI/API capabilities (`huf/permissions.py:1-19`) and is keyed on `frappe.session.user`; it has no notion of "this run executes with identity X regardless of who/what triggered it," no service accounts, and it is not consulted anywhere in the execution pipeline (no imports of `has_capability` under `huf/ai/`).

### Proposed design (not implemented here)

Introduce an explicit **execution identity** resolved once per run and recorded on the run log:

1. **Agent field** `execution_identity_mode`: `Invoking User` (default; today's interactive behavior) | `Fixed User` (a linked service `User`, e.g. `agent-billing@site`) | `Agent Service Account` (an auto-provisioned per-agent user holding only the roles the agent needs).
2. **Resolution point**: `AgentManager` / `run_agent_sync` resolves the identity at run start and applies it with `frappe.set_user(...)` inside a `try/finally` that restores the previous user — replacing the scattered `set_user` in `agent_hooks.py:148` and the implicit Administrator in `agent_scheduler.py:36`. Scheduler and webhook paths **must not** run as Administrator; a scheduled agent with no configured identity should fail loudly rather than escalate.
3. **Capability bridge**: once identity is explicit, `has_capability(execution_user, "tools.use")` etc. become meaningful on automation paths, closing Gap 2b.
4. **Auditability**: stamp `execution_user` and `initiating_actor` (who/what triggered the run: user, schedule, doc-event, webhook) on **Agent Run**, so tool calls in `Agent Tool Call` are attributable.
5. **Migration**: default all existing agents to `Invoking User`; a patch flags scheduled/webhook-triggered agents for operator review since those currently run privileged.

This is a moderate refactor (touches `agent_integration.py`, `agent_hooks.py`, `agent_scheduler.py`, Agent + Agent Run doctypes) and should be its own tracked task; it is the prerequisite for making the Gap 1/2 fixes hold uniformly across trigger paths.

---

## Remaining work

- Implement Gap 1 fixes 1–4 (est. small; three call sites + one manager method).
- Implement Gap 2 fixes 1–2 (est. small; `mcp_client.py` + MCP Server doctype).
- Track Gap 3 design as a separate task; land it before or with the flow/webhook hardening.
- The fixes above were **not** applied on this branch: the task packet restricts writable scope to `intake/sec-residual-gaps-audit.md`, so the "draft PR if bounded" clause of the acceptance criteria could not be exercised without violating scope (A28).
