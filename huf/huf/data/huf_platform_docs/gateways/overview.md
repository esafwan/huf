# Gateway Overview

A Gateway routes messages from messaging platforms (WhatsApp, Slack, Email, etc.) to Huf Agents or Flows.

## Gateway Configuration

Each Gateway doctype record specifies:

- gateway_name: Unique identifier for this gateway instance.
- provider: The messaging platform (WhatsApp, Messenger, Instagram, Telegram, Slack, Email, Google Chat, Microsoft Teams).
- is_enabled: Checkbox to enable or disable the gateway.
- integration_settings: Link to the Integration Settings doctype holding the provider's credentials.
- execution_user: The least-privileged Huf user as whom the gateway runs agents or flows (never use Administrator).
- description: Human-readable description of the gateway's purpose.

## Admission Policies

Gateways enforce access control via admission policies.

### Direct-Message Policy (direct_policy)

Controls whether senders can initiate direct messages to the gateway:

- Disabled: Direct messages are rejected.
- Open: Any sender can send direct messages without approval.
- Allow list: Senders must have an approved Gateway Access Entry with entry_type=Sender.
- Pairing: Senders receive a PAIR-XXXX pairing code and must send it to the administrator for approval.

When direct_policy=Pairing, the gateway creates a pending Gateway Access Entry with a unique PAIR-XXXX pairing code. If pairing_reply_enabled is checked (default), the gateway automatically sends the code to the sender via the messaging platform. The administrator approves the pairing code by calling approve_gateway_pairing(pairing_code) or by manually approving the Gateway Access Entry record.

### Room Policy (room_policy)

Controls whether messages in rooms/channels are processed:

- Disabled: Room messages are rejected.
- Allow list: Only approved rooms (Gateway Access Entry with entry_type=Room and state=Approved) are processed.
- Open: Any room can send messages without approval.

### Room Sender Policy (room_sender_policy)

Controls which senders in approved rooms can trigger automations (applied after room_policy):

- Allow list: Only approved senders in the room can trigger automations.
- Open: Any sender in an approved room can trigger automations.

mention_required (default checked): Require the gateway bot/agent name to be mentioned for room messages to be processed.

## Pairing Flow

When direct_policy=Pairing:

1. Sender sends a message to the gateway.
2. Gateway creates a pending Gateway Access Entry (entry_type=Sender, state=Pending, pairing_code=PAIR-XXXX).
3. If pairing_reply_enabled is checked, gateway sends the pairing code to the sender.
4. Administrator calls approve_gateway_pairing(PAIR-XXXX) or approves the Gateway Access Entry record manually.
5. Gateway Access Entry state changes to Approved, and the sender is granted direct-message access.

pairing_ttl_minutes (default 60): Pairing requests expire after this duration if not approved.

## Default Routing

When a message matches the admission policy, it is routed based on:

- default_target_type: Agent or Flow.
- default_agent: Agent name (if default_target_type=Agent).
- default_flow: Flow Definition name (if default_target_type=Flow).

If no route is configured, messages are rejected. Custom routing rules can be defined in a separate Gateway Routing Entry doctype (not documented here).

## Activity Tracking

Read-only fields track gateway status:

- last_event_at: Datetime of the most recent inbound or outbound event.
- last_error: The most recent error message or empty if healthy.
