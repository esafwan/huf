"""Breakpoint parking and debug launch helpers for Test-mode flow runs."""

from __future__ import annotations

import json
from typing import Any

import frappe
from frappe import _

from huf.ai.flow.runs import park
from huf.ai.flow.testrun import STORED_TEST, stored_mode
from huf.ai.flow.testrun.gate import is_test_run

DEBUG_KEY = "_huf_debug"
BREAKPOINT_REASON = "breakpoint"


def _fresh_is_test_run(flow_run) -> bool:
	"""Verify test-only mode both on the document and fresh from the database."""
	if not is_test_run(flow_run):
		return False
	name = getattr(flow_run, "name", None)
	if name and getattr(frappe, "db", None):
		try:
			db_mode = frappe.db.get_value("Agent Flow Run", name, "run_mode")
			if db_mode is not None and str(db_mode) != STORED_TEST:
				return False
		except Exception:
			return False
	return True


def _context_data(flow_run, settings: dict | None = None) -> dict:
	if isinstance(settings, dict) and settings.get("context") is not None:
		data = getattr(settings["context"], "data", None)
		if isinstance(data, dict):
			return data
	raw = getattr(flow_run, "context_json", None)
	if isinstance(raw, dict):
		return raw
	try:
		parsed = json.loads(raw or "{}")
	except (TypeError, ValueError):
		return {}
	return parsed if isinstance(parsed, dict) else {}


def should_break(flow_run, node_id: str, settings: dict | None = None) -> bool:
	"""Return True iff ``flow_run`` is a Test run with an active breakpoint on ``node_id``."""
	if not node_id or not _fresh_is_test_run(flow_run):
		return False
	data = _context_data(flow_run, settings)
	debug_cfg = data.get(DEBUG_KEY)
	if not isinstance(debug_cfg, dict):
		return False
	bps = debug_cfg.get("breakpoints")
	return isinstance(bps, list) and node_id in bps


def maybe_park_breakpoint(flow_run, node: dict, settings: dict | None = None):
	"""Park a Test run before executing ``node`` when a breakpoint is set on it.

	Returns ``Outcome.paused(...)`` on a fresh hit, or ``None`` if no breakpoint
	applies or the run is resuming from this exact breakpoint.
	"""
	node_id = str(node.get("id") or "")
	if not should_break(flow_run, node_id, settings):
		return None
	waiting = park.is_reentry(flow_run, node)
	if waiting and waiting.get("reason") == BREAKPOINT_REASON:
		return None
	return park.park_run(flow_run, node, park.ParkRequest(reason=BREAKPOINT_REASON, resume_at=None))


def _parse_json_arg(value: Any, expected_type: type, label: str) -> Any:
	if value is None:
		return None
	if isinstance(value, str):
		try:
			value = json.loads(value)
		except (json.JSONDecodeError, TypeError) as exc:
			raise frappe.ValidationError(_("Invalid JSON for {0}.").format(label)) from exc
	if not isinstance(value, expected_type):
		raise frappe.ValidationError(_("Invalid type for {0}.").format(label))
	return value


def prepare_debug_run_args(
	flow_id: str,
	mode: str,
	payload: dict,
	breakpoints=None,
	start_node_id: str | None = None,
	initial_context=None,
) -> tuple[dict, dict | None]:
	"""Validate and normalize debug launch options for ``api.run_flow``.

	Strictly refuses any debug parameter when ``mode != "test"``.
	"""
	has_debug = breakpoints is not None or bool(start_node_id) or initial_context is not None
	if not has_debug:
		return payload, None
	if mode != "test":
		frappe.throw(
			_("Debug options (breakpoints, start_node_id, initial_context) are only allowed in test mode."),
			frappe.ValidationError,
		)

	from huf.ai.flow.engine import strip_reserved_keys

	defn_raw = frappe.db.get_value("Flow Definition", flow_id, "definition_json")
	defn = json.loads(defn_raw) if isinstance(defn_raw, str) else (defn_raw or {})
	node_ids = {n.get("id") for n in (defn.get("nodes") or []) if n.get("id")}

	parsed_bps = _parse_json_arg(breakpoints, list, "breakpoints")
	if parsed_bps is not None:
		if not all(isinstance(b, str) and b in node_ids for b in parsed_bps):
			frappe.throw(_("Invalid breakpoint node ID."), frappe.ValidationError)

	if start_node_id is not None:
		if not isinstance(start_node_id, str) or start_node_id not in node_ids:
			frappe.throw(_("Invalid start_node_id."), frappe.ValidationError)

	parsed_ctx = _parse_json_arg(initial_context, dict, "initial_context")
	merged_payload = dict(payload or {})
	if parsed_ctx is not None:
		cleaned = strip_reserved_keys(parsed_ctx, defn)
		merged_payload = {**merged_payload, **cleaned}

	return merged_payload, {
		"breakpoints": list(parsed_bps or []),
		"start_node_id": start_node_id,
	}


def apply_debug_options(
	payload: dict | None,
	entry_node: str,
	defn: dict,
	mode: str,
	debug_options: dict | None,
) -> tuple[dict | None, str]:
	"""Apply validated debug options inside ``create_flow_run`` for Test runs only."""
	if not debug_options or stored_mode(mode) != STORED_TEST:
		return payload, entry_node

	out_payload = dict(payload or {})
	bps = debug_options.get("breakpoints")
	if isinstance(bps, list) and bps:
		out_payload[DEBUG_KEY] = {"breakpoints": [str(b) for b in bps if isinstance(b, str)]}

	start_node_id = debug_options.get("start_node_id")
	if start_node_id:
		node_ids = {n.get("id") for n in (defn or {}).get("nodes") or [] if n.get("id")}
		if start_node_id not in node_ids:
			frappe.throw(_("Invalid start_node_id."), frappe.ValidationError)
		entry_node = start_node_id

	return out_payload, entry_node
