# Email Gateway Setup

Email integration uses Huf's Frappe Communication engine and supports inbound and outbound email.

## Prerequisites

1. Huf instance with Email Account(s) configured in Frappe.
2. Huf instance with a publicly accessible HTTPS endpoint for webhooks (for inbound email).
3. SMTP credentials (outbound) and email parsing service or webhook integration (inbound).

## Setup Steps

1. Configure Frappe Email Account (if not already configured):
   - In Desk, navigate to Email Account
   - Set up SMTP server for outbound delivery
   - Configure inbound settings (POP3 or IMAP, or webhook endpoint if using email parsing service)

2. In Huf, create an Integration Settings record (its "service" field links to an Integration Service; select or create one for Email, not a "provider" field):
   - Add rows to its credentials table (Integration Credential: key/value) with keys: webhook_secret, sender_email
   - webhook_secret: Random secret string for webhook verification (required)
   - sender_email: Default outbound sender email address (optional; overrides Email Account default)

3. Create a Gateway doctype record:
   - gateway_name: Unique identifier (e.g., "Email Support Bot")
   - provider: Email
   - is_enabled: checked
   - integration_settings: Link to the Integration Settings record created above
   - execution_user: Least-privileged Huf user (never Administrator)
   - direct_policy: Configure access (Disabled/Allow list/Open; Pairing not supported for Email)
   - default_target_type: Agent or Flow
   - default_agent: Agent name to route messages to

4. Configure inbound email routing:
   - If using an email parsing service or webhook forwarder, set it to POST to: https://your-huf-instance/api/method/huf.ai.gateway_webhook.handle_gateway_webhook?gateway_name=<your Gateway record's name>
   - Include the webhook_secret in the X-Webhook-Secret header or as a secret query parameter
   - The service forwards inbound email as JSON to Huf

5. The gateway is now active. Inbound emails are parsed and routed to your Agent or Flow. Outbound replies are sent via Frappe Email Account.

## Email Format

Inbound email payloads must be JSON with at least:

- from: Sender email address
- to: Recipient email address(es)
- subject: Email subject line
- body: Email body text or HTML
- message_id: Unique identifier for the email (for idempotency)

Additional fields (cc, bcc, attachments) are optional and handled if present.
