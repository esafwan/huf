# Automation Scheduling Patterns

Automations with trigger_type=Schedule support three scheduling modes.

## Interval-Based Scheduling

For recurring intervals (hourly, daily, weekly, monthly, yearly), create an Automation Trigger with:

- trigger_type: Schedule
- schedule_type: Interval
- scheduled_interval: One of Hourly, Daily, Weekly, Monthly, Yearly
- interval_count: Repeat interval (legacy field, preserved for migration compatibility)
- timezone: Timezone string (e.g., "UTC", "America/New_York", "Europe/London")
- start_at: Optional datetime when the schedule becomes active
- end_at: Optional datetime when the schedule stops
- misfire_policy: Skip, Run Immediately, or Queue (if a scheduled run is missed)
- execution_mode: Realtime (instant execution) or Batch (same-day async, roughly 50% lower token cost)

Example: Daily Sales Register Report

Create an Automation named "Daily Sales Register Report" with:

1. automation_name: Daily Sales Register Report
2. agent: Your Sales Agent
3. instruction: Generate a sales register report with today's transactions and email it to the sales manager
4. conversation_mode: New (each run gets a fresh conversation)
5. notify_user: checked (notify on completion)

Add an Automation Trigger to run daily:

1. trigger_name: Daily Sales Trigger
2. trigger_type: Schedule
3. schedule_type: Interval
4. scheduled_interval: Daily
5. timezone: America/New_York (or your preferred timezone)
6. execution_mode: Realtime
7. misfire_policy: Run Immediately

The trigger fires every day at midnight in the specified timezone. If a run is missed (e.g., system maintenance), misfire_policy=Run Immediately executes it at the next opportunity.

## Cron-Based Scheduling

For precise scheduling, create an Automation Trigger with:

- trigger_type: Schedule
- schedule_type: Cron
- cron_expression: Standard cron syntax (5 fields: minute hour day-of-month month day-of-week)
- timezone: Timezone string
- start_at, end_at, misfire_policy, execution_mode: Same as Interval mode

Cron expression examples:

- 0 9 * * * : Every day at 9:00 AM
- 0 14 * * MON : Every Monday at 2:00 PM
- 0 0 1 * * : First day of every month at midnight
- */30 * * * * : Every 30 minutes

## One-Time Scheduling

For a single future execution, create an Automation Trigger with:

- trigger_type: Schedule
- schedule_type: Once
- run_at: A future datetime when the automation should run
- timezone: Timezone string (determines how run_at is interpreted)

The trigger fires exactly once at the specified time, then becomes inactive.

## Misfire and Batch Execution

misfire_policy controls behavior when a scheduled execution is missed:

- Skip: Abandon the missed run and continue on the next schedule.
- Run Immediately: Execute the missed run as soon as the scheduler resumes.
- Queue: Add the missed run to a batch queue for later processing.

execution_mode determines how the run is processed:

- Realtime: The Agent executes immediately and synchronously.
- Batch: The run is submitted to the provider's async batch queue for same-day completion at roughly 50% lower token cost.
