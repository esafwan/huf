# Doc Event and Webhook Triggers

## Doc Event Triggers

A Doc Event trigger fires when a document lifecycle event occurs on a specified DocType.

Create an Automation Trigger with:

- trigger_type: Doc Event
- reference_doctype: The DocType to monitor (e.g., "Sales Order", "Customer", "Invoice")
- doc_event: The lifecycle event to trigger on:
  - before_insert: Before a new document is inserted
  - after_insert: After a new document is inserted
  - validate: During document validation
  - before_save: Before any save (insert or update)
  - after_save: After any save
  - before_submit: Before document submission
  - on_submit: When document is submitted
  - on_update: When document is updated
  - after_submit: After document is submitted
  - on_cancel: When document is canceled
  - before_rename: Before document is renamed
  - after_rename: After document is renamed
  - on_trash: When document is deleted (trashed)
  - after_delete: After document is permanently deleted
- condition: Optional JavaScript condition evaluated against the document. The automation only runs if the condition returns true.
- prompt_field: Optional field name from the Reference DocType that contains the user's instruction for the agent.
- prompt_field_mode: How to treat prompt_field (Supplement: append to the automation's instruction, Override: replace it entirely).
- file_attachments: Optional table specifying which document fields or child tables contain files to attach to the automation.

## Webhook Triggers

A Webhook trigger fires when an HTTP request is sent to a generated webhook endpoint.

Create an Automation Trigger with:

- trigger_type: Webhook
- webhook_slug: The URL path segment for this webhook (e.g., "my-webhook-endpoint")
- webhook_key: A secret key for the webhook (treat as sensitive)
- allowed_methods: HTTP methods allowed (GET, POST, PUT, PATCH, DELETE, or ANY)
- auth_mode: Authentication method:
  - None: No authentication (open to any caller)
  - Webhook Key: X-Webhook-Key header must match webhook_key
  - Signature: Signature header must match a computed HMAC (requires signature_header and secret fields)
  - Basic Auth: Standard HTTP Basic Authentication (requires secret field)
  - Bearer Token: Authorization: Bearer header (requires secret field)
- signature_header: Name of the header containing the signature (required if auth_mode=Signature)
- secret: Secret value for HMAC computation or bearer token validation
- response_mode: Sync (respond immediately to the caller) or Async (queue the execution and return 202 Accepted)
- payload_mapping: Optional JavaScript code to extract or transform the webhook payload into automation input

The webhook is accessible at a generated URL path. The caller sends the HTTP request with the configured method and authentication. The webhook endpoint passes the request body and any extracted payload to the automation as input.
