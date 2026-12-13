# Copyright (c) 2026, Huf and contributors
# For license information, please see license.txt

"""Shared inbound-media handling for gateway adapters.

Saves inbound gateway attachments (WhatsApp voice notes, Slack file shares,
Messenger/Telegram images, etc.) as private Frappe Files and produces the
``files=`` reference shape that ``run_agent_sync`` accepts, so OCR, vision
and STT dispatch can pick them up exactly like chat-uploaded attachments.
"""

from __future__ import annotations

from typing import Any

import frappe


MAX_INBOUND_MEDIA_BYTES = 100 * 1024 * 1024  # 100 MB per attachment


def download_bytes(url: str, headers: dict | None = None, timeout: int = 30) -> bytes | None:
	"""Best-effort GET of a media URL. Returns None on any failure or when
	the payload exceeds MAX_INBOUND_MEDIA_BYTES."""
	try:
		import requests

		response = requests.get(url, headers=headers or {}, timeout=timeout, stream=True)
		if response.status_code != 200:
			frappe.logger("huf").warning(
				f"gateway_media: download failed ({response.status_code}) for {url}"
			)
			return None
		chunks = []
		total = 0
		for chunk in response.iter_content(chunk_size=1024 * 256):
			if not chunk:
				continue
			total += len(chunk)
			if total > MAX_INBOUND_MEDIA_BYTES:
				frappe.logger("huf").warning(
					f"gateway_media: download exceeded size cap, aborting {url}"
				)
				return None
			chunks.append(chunk)
		return b"".join(chunks)
	except Exception as exc:
		frappe.logger("huf").warning(f"gateway_media: download error for {url}: {exc!s}")
	return None


def save_inbound_media(
	*,
	gateway: str,
	media_id: str,
	kind: str,
	filename: str = "",
	mime_type: str = "",
	data: bytes | None = None,
) -> dict | None:
	"""Persist one inbound attachment as a private Frappe File.

	Returns the ``run_agent_sync`` files= entry shape, or None when the file
	could not be saved. Files are always private; failures never raise out of
	media handling.
	"""
	if not data:
		return None
	fname = (filename or f"{kind}_{media_id}").strip() or f"{kind}_{media_id}"
	try:
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": fname,
				"is_private": 1,
				"content": data,
				"attached_to_doctype": "Gateway Event",
				"attached_to_name": gateway,
			}
		)
		if mime_type:
			file_doc.file_type = mime_type
		file_doc.insert(ignore_permissions=True)
	except Exception as exc:
		frappe.logger("huf").warning(
			f"gateway_media: failed to save inbound media {media_id}: {exc!s}"
		)
		return None
	return {
		"file_id": file_doc.name,
		"file_url": file_doc.file_url,
		"is_image": 1 if kind == "image" else 0,
		"kind": kind,
	}


def media_file_entries(entries: list[dict]) -> list[dict]:
	"""Reduce saved-media entries to the minimal files= payload shape."""
	files = []
	for entry in entries:
		if not entry:
			continue
		files.append(
			{
				"file_id": entry["file_id"],
				"file_url": entry.get("file_url"),
				"is_image": entry.get("is_image", 0),
			}
		)
	return files


def attachments_note(entries: list[dict]) -> str:
	"""Human-readable note appended to the prompt when media is attached."""
	if not entries:
		return ""
	parts = []
	for entry in entries:
		if not entry:
			continue
		kind = entry.get("kind") or "file"
		if kind == "image":
			parts.append("an image (the user attached it; process it with your vision/OCR tools)")
		elif kind == "audio":
			parts.append("an audio recording (the user attached it; transcribe it with your speech-to-text tools)")
		else:
			parts.append(f"a {kind} file (the user attached it; extract its content with your document tools)")
	if not parts:
		return ""
	return "\n\n[Attached from " + (", ".join(parts)) + "]"


def event_media_items(raw_payload: Any) -> list[dict]:
	"""Read the media descriptors the ingest step stashed on the event payload."""
	if not isinstance(raw_payload, dict):
		return []
	items = raw_payload.get("_huf_media")
	if isinstance(items, list):
		return [item for item in items if isinstance(item, dict) and item.get("media_id")]
	return []
