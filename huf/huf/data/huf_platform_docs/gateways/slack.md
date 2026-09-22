# Slack Gateway Setup

Slack integration uses the Slack Bot API and requires a Slack app installed in your workspace.

## Prerequisites

1. Slack workspace with admin permissions.
2. Slack app created in the Slack API dashboard.
3. Huf instance with a publicly accessible HTTPS endpoint for webhooks.

## Setup Steps

1. Create a Slack app in the Slack API dashboard (api.slack.com):
   - Create a new app or select an existing one
   - Enable Events API (Huf receives Slack events over an HTTP webhook, not Socket Mode)

2. Configure the Slack app:
   - In OAuth & Permissions, set Scopes: chat:write, users:read (minimum required)
   - In App Home, enable messages and interactivity
   - Generate a Bot Token (starts with xoxb-)
   - In Basic Information, copy the app's Signing Secret

3. In Huf, create an Integration Settings record (its "service" field links to an Integration Service; select or create one for Slack, not a "provider" field):
   - Add two rows to its credentials table (Integration Credential: key/value): token and signing_secret
   - token: The Bot Token from step 2 (xoxb-...)
   - signing_secret: The Signing Secret from step 2 -- required; Huf's Gateway validation rejects a Slack gateway without it (this is checked separately from the adapter's own credential list)

4. Create a Gateway doctype record:
   - gateway_name: Unique identifier (e.g., "Slack Support Bot")
   - provider: Slack
   - is_enabled: checked
   - integration_settings: Link to the Integration Settings record created above
   - execution_user: Least-privileged Huf user (never Administrator)
   - room_policy: Configure channel access (Disabled/Allow list/Open)
   - room_sender_policy: Configure sender access (Allow list/Open)
   - mention_required: checked to require bot mention in channels
   - default_target_type: Agent or Flow
   - default_agent: Agent name to route messages to

5. Configure Slack Events in the Slack API dashboard:
   - Request URL: https://your-huf-instance/api/method/huf.ai.gateway_webhook.handle_gateway_webhook?gateway_name=<your Gateway record's name>
   - Subscribe to bot_message, message.channels, message.groups, message.im, message.mpim events

6. Install the app to your Slack workspace and grant requested permissions.

7. The gateway is now active. Messages in configured channels and direct messages are routed to your Agent or Flow.

## Pairing Flow (if direct_policy=Pairing)

1. New user sends a direct message to the Slack bot.
2. Gateway creates a pending Gateway Access Entry with a PAIR-XXXX code and sends it to the user via Slack DM.
3. Administrator calls approve_gateway_pairing(PAIR-XXXX) or manually approves the entry in Desk.
4. User is added to the Allow list and can now message the bot.
