# Microsoft Teams Gateway Setup

Microsoft Teams integration uses the Teams Bot Framework and requires an app registered in Azure AD.

## Prerequisites

1. Microsoft Azure AD tenant with application registration permissions.
2. Teams app registered in Azure AD with Bot Framework credentials.
3. Huf instance with a publicly accessible HTTPS endpoint for webhooks.

## Setup Steps

1. Register an application in Azure AD:
   - Go to Azure Portal > Azure Active Directory > App registrations > New registration
   - Set Name: Huf Teams Bot (or similar)
   - Set Redirect URI: https://your-huf-instance (for OAuth if needed)
   - Complete registration

2. Create a client secret:
   - In App registrations, select your app
   - Go to Certificates & secrets > New client secret
   - Copy the secret value (app_password)

3. Configure Bot Framework channel in Azure:
   - In Azure Portal, search for "Bot" or go to App Service > Application settings
   - Add Bot Channels Registration (or use Direct Line for Huf)
   - Enable Teams channel
   - Messaging endpoint: https://your-huf-instance/api/method/huf.ai.gateway_webhook.handle_gateway_webhook?gateway_name=<your Gateway record's name>

4. Retrieve credentials:
   - From Azure App registration: Application (client) ID = app_id
   - From Certificates & secrets: Client secret = app_password

5. In Huf, create an Integration Settings record (its "service" field links to an Integration Service; select or create one for Microsoft Teams, not a "provider" field):
   - Add rows to its credentials table (Integration Credential: key/value) with keys: app_id, app_password
   - app_id: Application (client) ID from step 4
   - app_password: Client secret from step 4

6. Create a Gateway doctype record:
   - gateway_name: Unique identifier (e.g., "Teams Support Bot")
   - provider: Microsoft Teams
   - is_enabled: checked
   - integration_settings: Link to the Integration Settings record created above
   - execution_user: Least-privileged Huf user (never Administrator)
   - room_policy: Configure team/channel access (Disabled/Allow list/Open)
   - default_target_type: Agent or Flow
   - default_agent: Agent name to route messages to

7. Install the Teams app:
   - In Teams Admin Center, upload or manage the app package
   - Add the bot to your Teams workspace

8. The gateway is now active. Messages from Teams channels and direct messages are routed to your Agent or Flow.
