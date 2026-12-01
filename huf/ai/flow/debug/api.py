"""Whitelisted debugger APIs for Test-mode flow runs."""

from __future__ import annotations

import frappe

from huf.ai.flow.debug.inspector import get_test_run_variables_data, resume_test_run
from huf.ai.flow.runs.access import require_run_access
from huf.ai.flow.testrun import step_test as st


@frappe.whitelist()
def get_test_run_variables(flow_run_id: str) -> dict:
	"""Inspect redacted context variables and step outputs of a Test flow run."""
	from huf.ai.flow.app_scope.api_guards import guard_run

	guard_run(flow_run_id, "view")
	require_run_access(flow_run_id, "read")
	return get_test_run_variables_data(flow_run_id)


@frappe.whitelist(methods=["POST"])
def resume_test_run_with_variables(
	flow_run_id: str,
	resume_node_id: str | None = None,
	overrides: str | dict | None = None,
) -> dict:
	"""Resume a breakpoint-paused Test run or fork a terminal Test run with overrides."""
	from huf.ai.flow.app_scope.api_guards import guard_run

	guard_run(flow_run_id, "edit")
	require_run_access(flow_run_id, "write", "write")
	st.check_rate()
	return resume_test_run(flow_run_id, resume_node_id=resume_node_id, overrides=overrides)
