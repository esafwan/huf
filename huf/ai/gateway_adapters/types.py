# Copyright (c) 2026, Huf and contributors
# For license information, please see license.txt

"""Immutable value objects shared by every gateway adapter."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class GatewayCredentialField:
	"""One provider configuration field that a gateway administrator supplies."""

	key: str
	label: str
	required: bool = True
	secret: bool = True
	description: str = ""

	def __post_init__(self) -> None:
		if not self.key.strip():
			raise ValueError("Credential field key is required")
		if not self.label.strip():
			raise ValueError("Credential field label is required")


@dataclass(frozen=True, slots=True)
class GatewayCredentialSchema:
	"""Ordered, validated credential schema declared by one adapter."""

	fields: tuple[GatewayCredentialField, ...]

	def __post_init__(self) -> None:
		keys = [field.key for field in self.fields]
		if len(keys) != len(set(keys)):
			raise ValueError("Credential field keys must be unique")

	def missing_required(self, credentials: Mapping[str, Any]) -> tuple[str, ...]:
		"""Return required keys absent or empty from a supplied credential mapping."""
		return tuple(field.key for field in self.fields if field.required and not credentials.get(field.key))


@dataclass(frozen=True, slots=True)
class GatewayCapabilities:
	"""Explicitly declared transport and outbound capabilities of an adapter."""

	ingress_transports: frozenset[str]
	supports_text_reply: bool = True
	supports_thread_reply: bool = False
	supports_media_reply: bool = False
	max_outbound_messages_per_second: float | None = None

	def __post_init__(self) -> None:
		if not self.ingress_transports:
			raise ValueError("At least one ingress transport is required")
		if any(not transport.strip() for transport in self.ingress_transports):
			raise ValueError("Ingress transport names must not be blank")
		if self.max_outbound_messages_per_second is not None and self.max_outbound_messages_per_second <= 0:
			raise ValueError("Outbound message rate limit must be positive")


@dataclass(frozen=True, slots=True)
class GatewayInboundMedia:
	"""One inbound attachment advertised by an adapter's normalization.

	Adapters never download or save the bytes during normalization (that
	happens at execution time via ``GatewayAdapter.fetch_media``); they only
	describe where the file can be fetched from.
	"""

	media_id: str
	kind: str  # "image" | "audio" | "video" | "document"
	url: str = ""
	filename: str = ""
	mime_type: str = ""

	def __post_init__(self) -> None:
		if not self.media_id.strip():
			raise ValueError("media_id is required")
		if not self.kind.strip():
			raise ValueError("kind is required")
		if self.kind not in {"image", "audio", "video", "document"}:
			raise ValueError("kind must be one of image, audio, video, document")

	def as_dict(self) -> dict[str, str]:
		return {
			"media_id": self.media_id,
			"kind": self.kind,
			"url": self.url,
			"filename": self.filename,
			"mime_type": self.mime_type,
		}

	@classmethod
	def from_dict(cls, data: Mapping[str, Any]) -> GatewayInboundMedia:
		return cls(
			media_id=str(data.get("media_id") or ""),
			kind=str(data.get("kind") or ""),
			url=str(data.get("url") or ""),
			filename=str(data.get("filename") or ""),
			mime_type=str(data.get("mime_type") or ""),
		)


@dataclass(frozen=True, slots=True)
class GatewayInboundRequest:
	"""Transport-neutral request data received from a provider."""

	body: bytes
	headers: Mapping[str, str] = field(default_factory=dict)
	query: Mapping[str, str] = field(default_factory=dict)
	method: str = "POST"


@dataclass(frozen=True, slots=True)
class NormalizedGatewayEvent:
	"""A verified provider event in the shape consumed by Huf Gateway ingress."""

	provider_event_id: str
	sender_id: str
	conversation_id: str
	message_text: str
	thread_id: str | None = None
	is_room: bool = False
	mentioned: bool = False
	raw_payload: Mapping[str, Any] = field(default_factory=dict)
	# Optional human-readable sender name (e.g. Telegram @handle or first
	# name). Defaults to "" so adapters that don't populate it -- every
	# adapter but Telegram today -- need no changes; a pending pairing entry
	# then falls back to the bare "Sender <id>" label.
	display_name: str = ""
	# Optional inbound attachments advertised by the adapter (WhatsApp voice
	# notes, Slack file shares, etc.). Empty by default so adapters without
	# media support need no changes.
	media: tuple[GatewayInboundMedia, ...] = ()

	def __post_init__(self) -> None:
		for name in ("provider_event_id", "sender_id", "conversation_id"):
			if not getattr(self, name).strip():
				raise ValueError(f"{name} is required")


@dataclass(frozen=True, slots=True)
class GatewayReply:
	"""A provider-neutral outbound text reply to a normalized event."""

	conversation_id: str
	text: str
	thread_id: str | None = None
	reply_to_provider_message_id: str | None = None

	def __post_init__(self) -> None:
		if not self.conversation_id.strip():
			raise ValueError("conversation_id is required")
		if not self.text.strip():
			raise ValueError("Reply text is required")


@dataclass(frozen=True, slots=True)
class OutboundDelivery:
	"""The provider receipt returned after a reply has been accepted."""

	provider_message_id: str
	accepted: bool = True
	provider_response: Mapping[str, Any] = field(default_factory=dict)

	def __post_init__(self) -> None:
		if not self.provider_message_id.strip():
			raise ValueError("provider_message_id is required")
