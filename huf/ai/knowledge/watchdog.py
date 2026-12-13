"""Watchdog for knowledge ingestion items stuck in "Processing".

If a background worker dies mid-processing (OOM kill, deploy restart, crash),
Knowledge Input records (and, once the bulk machinery is ported, Ingestion
Job Item records) are left in "Processing" forever — the only recovery path
used to be a manual requeue from bench console, since the UI disables the
Reprocess button while status is "Processing".

This scheduled job scans for items stuck in "Processing" past a timeout
threshold and marks them as failed with a clear, actionable error message.
It is best-effort: any exception is caught, logged, and never raised so a
watchdog failure can never disturb the scheduler itself.
"""

import frappe
from datetime import timedelta

from frappe.utils import cint, now_datetime

# Items stuck in "Processing" longer than this are considered dead.
# Overridable via site_config key: huf.knowledge.stuck_timeout_minutes
DEFAULT_STUCK_TIMEOUT_MINUTES = 30

# Distinct handler name; registered under scheduler_events cron "*/10 * * * *".
# (Intentionally different from huf.ai.agent_integration.recover_stalled_agent_runs.)


def recover_stuck_knowledge_items():
	"""Scheduled entry point: mark stuck "Processing" knowledge items as failed.

	Scans Knowledge Input, and Ingestion Job Item when that DocType exists
	(future-proofing for the bulk-ingestion port). Never raises.
	"""
	try:
		timeout_minutes = _get_stuck_timeout_minutes()
		cutoff = now_datetime() - timedelta(minutes=timeout_minutes)

		_scan_doctype("Knowledge Input", cutoff)
		if frappe.db.exists("DocType", "Ingestion Job Item"):
			_scan_doctype("Ingestion Job Item", cutoff)
			_rescue_stuck_ingestion_jobs()
	except Exception:
		frappe.log_error(
			title="Knowledge Watchdog",
			message=frappe.get_traceback(),
		)


def _get_stuck_timeout_minutes():
	"""Resolve the stuck timeout in minutes from site_config, with sane fallback."""
	raw = frappe.conf.get("huf.knowledge.stuck_timeout_minutes")
	try:
		minutes = cint(raw)
	except Exception:
		minutes = DEFAULT_STUCK_TIMEOUT_MINUTES
	if minutes <= 0:
		minutes = DEFAULT_STUCK_TIMEOUT_MINUTES
	return minutes


def _scan_doctype(doctype, cutoff):
	"""Mark records of `doctype` stuck in Processing since before `cutoff` as failed."""
	try:
		stuck = frappe.get_all(
			doctype,
			filters={"status": "Processing"},
			fields=["name", "modified"],
			limit=0,
		)
	except Exception:
		frappe.log_error(
			title="Knowledge Watchdog",
			message=f"Failed to scan {doctype} for stuck items:\n{frappe.get_traceback()}",
		)
		return

	failed_status = _resolve_failed_status(doctype)
	if not failed_status:
		return

	for item in stuck:
		if item.modified and item.modified >= cutoff:
			# Still within the timeout window; may be actively processing.
			continue
		if _item_has_lease(doctype, item.name):
			# Actively being processed (bulk orchestrator holds a Redis
			# lease); `modified` does not advance because statuses are
			# written with update_modified=False, so age alone is not a
			# staleness signal.
			continue
		try:
			frappe.db.set_value(
				doctype,
				item.name,
				{
					"status": failed_status,
					"error_message": _watchdog_error_message(doctype),
				},
				update_modified=True,
			)
			frappe.logger("knowledge_watchdog").info(
				f"Watchdog: marked stuck {doctype} {item.name} as {failed_status}"
			)
		except Exception:
			frappe.log_error(
				title="Knowledge Watchdog",
				message=f"Failed to mark stuck {doctype} {item.name} as failed:\n{frappe.get_traceback()}",
			)

	frappe.db.commit()


def _item_has_lease(doctype, name) -> bool:
	"""True when the bulk orchestrator holds an active processing lease for
	this item (i.e. a worker is genuinely mid-item right now)."""
	try:
		return bool(frappe.cache().get_value(f"huf:bulk:item-lease:{name}"))
	except Exception:
		return False


def _rescue_stuck_ingestion_jobs():
	"""Finalize Ingestion Job headers whose items have all reached terminal
	states (e.g. the batch counter was lost to a Redis flush, or a worker
	died after the last item finished). Never raises."""
	try:
		if not frappe.db.exists("DocType", "Ingestion Job"):
			return
		jobs = frappe.get_all(
			"Ingestion Job",
			filters={"status": ["in", ["Processing", "Scanning"]]},
			fields=["name", "failed"],
			limit=0,
		)
	except Exception:
		frappe.log_error(
			title="Knowledge Watchdog",
			message=f"Failed to scan Ingestion Job headers:\n{frappe.get_traceback()}",
		)
		return
	from frappe.utils import now_datetime

	for job in jobs:
		try:
			stuck = frappe.db.count(
				"Ingestion Job Item",
				{"ingestion_job": job.name, "status": ["in", ["Pending", "Processing"]]},
			)
			if stuck:
				continue
			frappe.db.set_value(
				"Ingestion Job",
				job.name,
				{
					"status": "Completed" if not job.failed else "Completed with Errors",
					"finished_at": now_datetime(),
				},
				update_modified=True,
			)
			frappe.logger("knowledge_watchdog").info(
				f"Watchdog: finalized stuck Ingestion Job {job.name}"
			)
		except Exception:
			frappe.log_error(
				title="Knowledge Watchdog",
				message=f"Failed to finalize stuck Ingestion Job {job.name}:\n{frappe.get_traceback()}",
			)

	frappe.db.commit()


def _resolve_failed_status(doctype):
	"""Pick the terminal failure status the doctype actually defines.

	Knowledge Input uses "Error"; the bulk Ingestion Job Item uses "Failed".
	Returns None when neither is defined so we never write an invalid status.
	"""
	try:
		meta = frappe.get_meta(doctype)
		status_field = meta.get_field("status")
		options = [o.strip() for o in (status_field.options or "").split("\n") if o.strip()]
	except Exception:
		return "Error"

	if "Failed" in options:
		return "Failed"
	if "Error" in options:
		return "Error"
	return None


def _watchdog_error_message(doctype, timeout_minutes=None):
	if timeout_minutes is None:
		timeout_minutes = _get_stuck_timeout_minutes()
	return (
		f"Watchdog: processing did not complete within {timeout_minutes} minutes "
		f"(worker may have died mid-processing). Marked as failed automatically. "
		f"Use Reprocess to retry this {doctype} item."
	)
