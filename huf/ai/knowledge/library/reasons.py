"""Plain-language reasons for knowledge failures. Never returns raw exception text."""

import re

# (pattern, reason) checked in order against the lower-cased raw message.
MODEL_NOT_FOUND = "That embedding model was not found for this provider."
DIMENSION_MISMATCH = "The embedding model does not match this source. Switch back to the original model, or rebuild the source in Settings."
# Our own check states both sizes; keep them in the sentence.
# Older stored messages used "embedding size (N) does not match this source (M)"; keep reading them.
_SIZES = re.compile(r"gives (\d+) values but the source expects (\d+)|embedding size \((\d+)\) does not match this source \((\d+)\)")

_PATTERNS: list[tuple[str, str]] = [
	# Before the generic "not supported"/404 rules: providers word a missing model many ways.
	(
		r"notfounderror|model_not_found|no such model|models?/[\w.:-]+ (is )?not found|"
		r"model [^.]{0,80}(not found|does not exist|not available)|not found for api version",
		MODEL_NOT_FOUND,
	),
	(r"401|unauthori[sz]ed|invalid api key|api key not valid|api_key_invalid|authentication", "The API key was rejected. Check it in the AI provider settings."),
	(r"403|forbidden|permission", "Access was denied. Check the credentials and permissions."),
	(r"429|rate limit|too many requests|quota|resource.?exhausted", "The AI provider is limiting requests. Try again in a few minutes."),
	(r"dimension|expects \d+|assertionerror|vector size", DIMENSION_MISMATCH),
	(
		r"collection.*(missing|not found|deleted)|index.*(missing|not found)",
		"The search index is missing. Rebuild the source in Settings.",
	),
	(r"timed out|timeout|worker died", "Processing was interrupted. Try again."),
	(
		r"connection (refused|reset)|unreachable|could not connect|resolve|name or service",
		"We could not reach the search server. Check its address in Settings.",
	),
	(r"needs a sign-in", "This address is private. Share the Google Sheet or page publicly, then try again."),
	(r"encrypted|password.protected", "This file is protected with a password."),
	(r"unsupported|not supported|unknown file", "This file type is not supported."),
	(r"empty|no text", "No readable text was found in this file."),
]
_GENERIC = "We could not read this file."
_GENERIC_SOURCE = "Search is unavailable. Open the source to see why."


def friendly_reason(raw: str | None, *, source: bool = False) -> str:
	"""Map a raw error message to a short sentence a person can act on."""
	text = (raw or "").lower()
	sizes = _SIZES.search(text)
	if sizes:
		actual, expected = (sizes.group(1), sizes.group(2)) if sizes.group(1) else (sizes.group(3), sizes.group(4))
		return (
			f"The embedding model does not match this source: it gives {actual} values but the source expects {expected}. "
			"Switch back to the original model, or rebuild the source in Settings."
		)
	for pattern, reason in _PATTERNS:
		if re.search(pattern, text):
			return reason
	return _GENERIC_SOURCE if source else _GENERIC
