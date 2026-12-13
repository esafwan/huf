"""Slack Events webhook handler."""
import frappe
import json
from huf.ai.gateway_service import ingest_gateway_event

@frappe.whitelist(allow_guest=True, methods=["POST"])
def handle_slack_event():
    gateway_name = frappe.request.args.get("gateway_name") if frappe.request is not None else None
    body = frappe.request.get_data(as_text=True)
    payload = json.loads(body)

    if payload.get("type") == "url_verification":
        from werkzeug.wrappers import Response
        return Response(json.dumps({"challenge": payload.get("challenge")}), status=200, mimetype="application/json")

    if not gateway_name or not frappe.db.exists("Gateway", gateway_name):
        frappe.log_error("Slack Debug - Early Return", f"Unknown gateway: '{gateway_name}'")
        return {"error": "Unknown gateway"}

    gateway = frappe.get_doc("Gateway", gateway_name)
    if gateway.provider != "Slack" or not gateway.is_enabled:
        frappe.log_error("Slack Debug - Early Return", f"Gateway inactive or wrong provider. Provider: {gateway.provider}, Enabled: {gateway.is_enabled}")
        return {"error": "Gateway is inactive"}

    event = payload.get("event") or {}
    if event.get("type") in ("message", "app_mention") and not event.get("bot_id"):
        context = {
            "sender_id": str(event.get("user") or ""),
            "conversation_id": str(event.get("channel") or ""),
            "thread_id": str(event.get("thread_ts") or event.get("ts") or ""),
            "message_text": str(event.get("text") or ""),
            "is_room": str(event.get("channel") or "").startswith("C"),
            "mentioned": "<@" in str(event.get("text") or ""),
        }

        media_items = []
        for idx, slack_file in enumerate(event.get("files") or []):
            url = slack_file.get("url_private_download") or slack_file.get("url_private")
            if not url:
                continue
            mimetype = str(slack_file.get("mimetype") or "")
            filetype = str(slack_file.get("filetype") or "")
            if mimetype.startswith("image/") or filetype in ("png", "jpg", "jpeg", "gif", "webp", "heic"):
                kind = "image"
            elif mimetype.startswith("audio/") or filetype in ("mp3", "m4a", "wav", "ogg", "opus"):
                kind = "audio"
            elif mimetype.startswith("video/"):
                kind = "video"
            else:
                kind = "document"
            media_items.append(
                {
                    "media_id": str(slack_file.get("id") or f"{event.get('ts')}:{idx}"),
                    "kind": kind,
                    "url": url,
                    "filename": str(slack_file.get("name") or "") or f"{kind}_{idx}",
                    "mime_type": mimetype,
                }
            )
        if media_items:
            context["media"] = media_items

        ingest_gateway_event(
            gateway.name,
            str(event.get("client_msg_id") or event.get("ts")),
            context,
            verified_sender=True,
            raw_payload=payload,
        )
    else:
        frappe.log_error("Slack Debug - Event Ignored", f"Event Type: {event.get('type')}, Bot ID: {event.get('bot_id')}")
        
    return {"ok": True}
