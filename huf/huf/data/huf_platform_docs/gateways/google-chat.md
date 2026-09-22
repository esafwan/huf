# Google Chat Gateway Setup

Google Chat integration uses the Google Chat REST API and requires a service account with the chat.bot scope.

## Prerequisites

1. Google Cloud project with Google Chat API enabled.
2. Service account with the chat.bot scope (https://www.googleapis.com/auth/chat.bot).
3. Service account JSON key file.
4. Huf instance with a publicly accessible HTTPS endpoint for webhooks.

## Setup Steps

1. In Google Cloud Console, create or select a project and enable the Google Chat API:
   - Navigate to APIs & Services > Enabled APIs & services
   - Search for and enable "Google Chat API"

2. Create a service account:
   - Navigate to Credentials > Create Credentials > Service Account
   - Grant it the chat.bot scope

3. Download the service account JSON key:
   - In Service Accounts, select the service account
   - Go to Keys > Add Key > Create new key > JSON
   - Save the JSON file locally

4. Create a Google Chat app in Google Workspace Admin:
   - Workspace Admin > Apps > Google Chat & classic Hangouts > Configure
   - Add a new app with HTTP endpoint integration
   - Set Authorization: Service account
   - Set Webhook URL: https://your-huf-instance/api/method/huf.ai.gateway_webhook.handle_gateway_webhook?gateway_name=<your Gateway record's name>
   - Save the project number from the Chat app configuration (used as "audience")

5. In Huf, create an Integration Settings record (its "service" field links to an Integration Service; select or create one for Google Chat, not a "provider" field):
   - Add rows to its credentials table (Integration Credential: key/value) with keys: audience, service_account_key, webhook_url
   - audience: Google Cloud project number (from step 4)
   - service_account_key: The full JSON key from step 3 (paste the entire JSON)
   - webhook_url: Optional incoming webhook URL (fallback transport only)

6. Create a Gateway doctype record:
   - gateway_name: Unique identifier (e.g., "Google Chat Support Bot")
   - provider: Google Chat
   - is_enabled: checked
   - integration_settings: Link to the Integration Settings record created above
   - execution_user: Least-privileged Huf user (never Administrator)
   - room_policy: Configure space access (Disabled/Allow list/Open)
   - default_target_type: Agent or Flow
   - default_agent: Agent name to route messages to

7. The gateway is now active. Messages from Google Chat spaces are routed to your Agent or Flow based on room_policy settings.

## Service Account Key Security

The service account JSON key contains sensitive credentials. Store it securely:
- Never commit to version control
- Use Integration Settings' Password field for secure storage
- Restrict access in Google Cloud Console (IAM binding)
