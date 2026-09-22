# Doc Event and Webhook Triggers

## Doc Event Triggers

A Doc Event trigger fires when a document lifecycle event occurs on a specified DocType.

Create an Automation Trigger with:

- trigger_type: Doc Event
- reference_doctype: The DocType to monitor (e.g., "Sales Order", "Customer", "Invoice")
- doc_event: The lifecycle event to trigger on:
  - before_insert, after_insert, validate, before_save, after_save,
    before_submit, on_submit, on_update, after_submit, on_cancel,
    before_rename, after_rename, on_trash, after_delete
- condition: Optional Python expression, evaluated via frappe.safe_eval with
  `doc` bound to the triggering document (e.g. `doc.status == "Open"`) --
  not JavaScript. The automation only runs if it evaluates truthy.
- prompt_field: Optional field name on the reference DocType whose value
  becomes (part of) the agent's instruction for this run.
- prompt_field_mode: Supplement (append to the automation's instruction) or
  Override (replace it entirely) when prompt_field has a value.
- file_attachments: Optional table specifying which document fields or
  child tables contain files to attach to the automation run.

## Webhook Triggers

A Webhook trigger fires when an HTTP request hits a generated endpoint tied
to this trigger's webhook_slug. The doctype declares more than the current
handler (huf.ai.automation_webhook.handle_automation_webhook) implements --
be accurate with the user about what actually works today:

**Implemented (V1):**
- webhook_slug: routes the request to this specific trigger; it is the only
  input used to select which Automation/Trigger runs.
- webhook_key + the `X-Webhook-Key` request header: the only auth that is
  actually enforced. The caller must send this exact header value.
- The raw request body is parsed and passed to the automation as inert
  trigger_context input.

**Declared on the doctype but NOT implemented by the current handler --
selectable in the UI but has no effect:**
- auth_mode's other options (Signature, Basic Auth, Bearer Token), and the
  signature_header / secret fields that go with them.
- allowed_methods (no method restriction is enforced).
- response_mode (Sync/Async -- there is no async/queued path; every call is
  handled inline).
- payload_mapping (no payload transformation is applied; the automation
  always receives the raw body).

If a user needs signature verification, a restricted HTTP method, or payload
transformation for a webhook trigger, say plainly that only the shared-secret
header (webhook_key / X-Webhook-Key) is live today rather than configuring
one of the unimplemented options and letting it silently do nothing.
