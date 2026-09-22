# WhatsApp Gateway Setup

WhatsApp integration uses the Meta WhatsApp Cloud API and requires a business account with a connected phone number.

## Prerequisites

1. Meta Business Account with access to WhatsApp Business Platform.
2. Verified Business Phone Number registered in WhatsApp Manager.
3. Permanent or System User access token from Meta.
4. Huf instance with a publicly accessible HTTPS endpoint for webhooks.

## Setup Steps

1. Create Meta App (if not already created) and configure WhatsApp product in Meta App Manager.

2. In Meta App Manager, retrieve:
   - Phone Number ID: Found in WhatsApp Manager under your phone number
   - Access Token: Generate in Meta App Manager (System User recommended for production)
   - App Secret: Found in App Settings > Basic

3. In Huf, create an Integration Settings record (its "service" field links to an Integration Service; select or create one for WhatsApp, not a "provider" field):
   - Add rows to its credentials table (Integration Credential: key/value) with keys: phone_number_id, access_token, app_secret, webhook_verify_token
   - webhook_verify_token: Choose any random string (you define this; Meta does not)

4. Create a Gateway doctype record:
   - gateway_name: Unique identifier (e.g., "WhatsApp Sales Bot")
   - provider: WhatsApp
   - is_enabled: checked
   - integration_settings: Link to the Integration Settings record created above
   - execution_user: Least-privileged Huf user (never Administrator)
   - direct_policy: Configure access (Disabled/Pairing/Allow list/Open)
   - default_target_type: Agent or Flow
   - default_agent: Agent name to route messages to

5. Configure webhook in Meta App Manager:
   - Webhook URL: https://your-huf-instance/api/method/huf.ai.gateway_webhook.handle_gateway_webhook?gateway_name=<your Gateway record's name>
   - Verify Token: Use the webhook_verify_token from step 3
   - Subscribe to messages webhook events

6. The gateway is now active. Inbound messages are routed to your configured Agent or Flow based on direct_policy and room_policy settings.

## Pairing Flow (if direct_policy=Pairing)

1. New sender sends a message to the WhatsApp bot.
2. Gateway creates a pending Gateway Access Entry with a PAIR-XXXX code and sends it to the sender via WhatsApp.
3. Administrator calls approve_gateway_pairing(PAIR-XXXX) or manually approves the entry in Desk.
4. Sender is added to the Allow list and can now message the bot.
