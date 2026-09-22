# Automation Scheduling Patterns

Automations with trigger_type=Schedule use an Automation Trigger row to say
when they run. The Automation Trigger doctype declares three schedule_type
values (Interval, Cron, Once), but as of this writing the live scheduler
(huf.ai.automation_scheduler.run_due_automations) only implements Interval:
it reads scheduled_interval and interval_count and ignores schedule_type,
cron_expression, and run_at entirely. Do not tell a user that Cron or
"once at a specific time" scheduling works today -- only Interval does.

## Interval-Based Scheduling (the only mode that actually runs)

Create an Automation Trigger with:

- trigger_type: Schedule
- scheduled_interval: One of Hourly, Daily, Weekly, Monthly, Yearly
- interval_count: How many of that unit between runs (default 1 -- e.g.
  scheduled_interval=Daily + interval_count=2 means every 2 days)

How timing actually works: when the trigger is first created (or re-enabled
with no next_execution set), Huf computes next_execution as "now +
interval_count x scheduled_interval" -- i.e. relative to whatever moment you
create/activate it, not anchored to midnight or any fixed wall-clock time.
After each run, the scheduler advances next_execution the same way, again
relative to the fire time. Creating a Daily trigger at 3:47 PM means it will
keep firing at roughly 3:47 PM every day (subject to how promptly the
scheduler's own tick runs).

The doctype also has a timezone field, but the current scheduler does not
read it when computing next_execution -- treat times as system server time
until that changes.

misfire_policy and execution_mode are read and honored regardless of
schedule_type:

- misfire_policy: Skip, Run Immediately, or Queue (behavior if a scheduled
  run was missed, e.g. site downtime).
- execution_mode: Realtime (agent runs immediately and synchronously) or
  Batch (submitted to the provider's async batch queue, same-day
  completion, roughly 50% lower token cost per common LLM provider batch
  pricing).

start_at / end_at bound the window the trigger is allowed to fire in.

### Worked example: "set up a daily Sales Register report"

1. Create (or reuse) an Automation:
   - automation_name: Daily Sales Register Report
   - agent: an agent that can actually produce this (see
     find_existing_agents / discover_site_capabilities first -- an
     Automation just re-runs whatever instruction you give an Agent, it
     does not run ERPNext reports itself)
   - instruction: e.g. "Generate today's Sales Register report and share a
     summary"
   - conversation_mode: New (each run gets a fresh conversation)

2. Add an Automation Trigger:
   - trigger_type: Schedule
   - scheduled_interval: Daily
   - interval_count: 1
   - execution_mode: Realtime (unless the report is large/slow, then Batch)
   - misfire_policy: Run Immediately (so a missed day still runs once
     the site is back up, instead of silently skipping it)

3. The Automation starts in Draft. It only actually fires once its status
   is moved to Active (resume_automation / activate_automation) -- creating
   it is not enough on its own.

## Cron and Once (declared, not yet executed)

schedule_type=Cron (with cron_expression) and schedule_type=Once (with
run_at) are valid values you can set on an Automation Trigger record, and
validation will accept them, but run_due_automations() never inspects
schedule_type, so a Cron or Once trigger will not fire on its own today.
If a user specifically needs cron-precision or a single future run, say so
plainly rather than configuring one of these and letting it silently never
fire -- Interval is the only mode to rely on.
