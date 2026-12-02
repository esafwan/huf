"""Run count and last-run time shown in the agent header.

``Agent.total_run`` / ``Agent.last_run`` are denormalized and only written when a run starts
through two code paths, so agents with older runs (after an upgrade) or runs from other paths
show "Last run never - 0 runs". The header reads the live numbers instead; rows with a NULL
``start_time`` fall back to ``creation``.
"""

import frappe


def live_run_stats(agent_name: str) -> tuple[int, object]:
	"""(count, newest timestamp) of the agent's real runs, excluding draft tests."""
	rows = frappe.db.sql(
		"""select count(*), max(coalesce(start_time, creation)) from `tabAgent Run`
		where agent=%s and coalesce(run_kind, '') != 'draft_test'""",
		(agent_name,),
	)
	count, newest = rows[0] if rows else (0, None)
	return int(count or 0), newest


def reconcile_stats(stored_total, stored_last, live_total, live_last) -> tuple[int, object]:
	"""Prefer the live numbers whenever they show more than the stored ones."""
	total = max(int(stored_total or 0), int(live_total or 0))
	last = stored_last
	if live_last and (not stored_last or str(live_last) > str(stored_last)):
		last = live_last
	return total, last


# --- Agent Run.cost_source labels ---
# Huf computes run cost from a price table (custom AI Model pricing, else the LiteLLM table);
# providers do not report a cost. Only an explicit provider-sent cost is "provider_reported".
def resolve_cost_source(model_name, cost, provider_cost=None, _pricing_lookup=None):
	"""Return one of unknown / provider_reported / custom / litellm."""
	if provider_cost is not None:
		return "provider_reported"
	if cost is None:
		return "unknown"
	try:
		if _pricing_lookup is None:
			from huf.ai.cost_calculator import get_model_pricing as _pricing_lookup
		if model_name and _pricing_lookup(model_name) is not None:
			return "custom"
	except Exception:  # noqa: S110, BLE001
		pass
	return "litellm" if cost else "unknown"


def mark_citations(run_name, text):
	"""Record citation post-check results for a finished run (lazy import keeps startup light)."""
	from huf.ai.knowledge.citations.postcheck import mark_run_citations

	mark_run_citations(run_name, text)
