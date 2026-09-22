# Telegram Gateway Setup

Telegram integration uses the Telegram Bot API and requires a bot created via BotFather.

## Prerequisites

1. Telegram account.
2. Telegram bot created via BotFather (@BotFather in Telegram).
3. Huf instance with a publicly accessible HTTPS endpoint for webhooks.

## Setup Steps

1. In Telegram, open a chat with BotFather (@BotFather):
   - Send /newbot
   - Follow the prompts to create a bot
   - BotFather provides a bot token (e.g., 123456789:ABCdefGHIjklmnoPQRstuvWXYZabcdefGHI)

2. In Huf, create an Integration Settings record (its "service" field links to an Integration Service; select or create one for Telegram, not a "provider" field):
   - Add rows to its credentials table (Integration Credential: key/value) with keys: token, webhook_secret
   - token: The bot token from BotFather
   - webhook_secret: Choose any random string (you define this for webhook signature verification)

3. Create a Gateway doctype record:
   - gateway_name: Unique identifier (e.g., "Telegram Support Bot")
   - provider: Telegram
   - is_enabled: checked
   - integration_settings: Link to the Integration Settings record created above
   - execution_user: Least-privileged Huf user (never Administrator)
   - direct_policy: Configure access (Disabled/Pairing/Allow list/Open)
   - default_target_type: Agent or Flow
   - default_agent: Agent name to route messages to

4. Set up webhook in Telegram via the Bot API (you configure this manually in the Gateway record):
   - Webhook URL: https://your-huf-instance/api/method/huf.ai.gateway_webhook.handle_gateway_webhook?gateway_name=<your Gateway record's name>
   - Secret token: Use the webhook_secret from step 2

5. The gateway is now active. Inbound messages from Telegram users are routed to your configured Agent or Flow.

## Pairing Flow (if direct_policy=Pairing)

1. New Telegram user sends a message to the bot.
2. Gateway creates a pending Gateway Access Entry with a PAIR-XXXX code and sends it to the user via Telegram.
3. Administrator calls approve_gateway_pairing(PAIR-XXXX) or manually approves the entry in Desk.
4. User is added to the Allow list and can now message the bot.
