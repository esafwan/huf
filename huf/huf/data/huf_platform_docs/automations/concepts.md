# Automation Concepts

An Automation is a configuration that runs an Agent on an instruction, triggered by a schedule, document event, webhook, app event, or manual request.

## Automation Lifecycle

Every Automation begins in Draft status. Use the API or Desk to transition it through these states:

- Draft: Initial state after creation. A trigger-initiated run (Schedule/Doc Event/Webhook/App Event) is rejected while the Automation is Draft, Paused, Error, or Archived -- only Active runs on its triggers. "Run Now" (Manual, no trigger) is not gated this way.
- Active: Triggers are enabled. The Automation runs according to its trigger conditions.
- Paused: Automation is temporarily suspended. Triggers remain defined but inactive.
- Error: A trigger encountered a fatal error (e.g., invalid configuration, permission denied). Check last_error for details.
- Archived: Automation is no longer in use. Triggers are disabled permanently.

Read-only fields track execution history:

- last_run: Link to the most recent Agent Run doctype record.
- last_execution: Datetime of the most recent trigger fire.
- last_status: Status of the most recent execution attempt.
- next_execution: Scheduled time of the next trigger (for Schedule-type triggers).
- total_runs: Count of all execution attempts (success and failure both increment it -- check last_status/last_error for the outcome of the most recent one).
- last_error: Error message from the most recent failed execution.

## Automation and Agent Relationship

An Automation specifies:

- agent: The Agent name this Automation runs as (required).
- instruction: The text sent to the agent as its task (required).
- model_override: Optional AI Model to use instead of the Agent's default.
- run_as_user: Optional User to run the Agent as (defaults to system user if unset).
- conversation_mode: How the execution context is handled (New/Dedicated/No-UI).
- conversation: If conversation_mode is Dedicated, the Agent Conversation to reuse.
- notify_user: Checkbox to notify the user when execution completes.

## Automation Trigger Relationship

An Automation can have multiple Automation Trigger child records. Each trigger defines when and how the Automation runs:

- A Schedule trigger fires on a schedule (interval, cron expression, or one-time).
- A Doc Event trigger fires when a document is created, updated, submitted, or canceled.
- A Webhook trigger fires when an HTTP request arrives at a generated webhook endpoint.
- An App Event trigger fires on custom application events.
- A Manual trigger fires only when explicitly invoked (via API or "Run Now" action).

One Automation with multiple triggers means the same instruction can run via any matching trigger condition. For example, an Automation can have both a daily Schedule trigger and a Doc Event trigger that fires when a specific document is saved.

## "Run Now" vs Scheduled Execution

Triggering an Automation manually (via API or Desk "Run Now" button) executes it immediately, bypassing its Trigger schedule. The execution still creates an Agent Run record and respects the Automation's conversation_mode and notify_user settings.

Scheduled triggers (trigger_type=Schedule) run on their defined schedule. Use misfire_policy to control behavior if a scheduled execution is missed: Skip (do not run), Run Immediately (run as soon as possible), or Queue (add to the execution queue for batch processing).
