"""
Remote Agent Federation API Endpoints.

Exposes Frappe whitelisted endpoints for remote agent discovery, run lifecycle management,
and event streaming over HUF-native federation protocol and other adapter standards.

IMPLEMENTATION STATUS:
- list_agents() and get_agent_manifest() are implemented (discovery layer).
- create_run(), get_run(), get_run_events(), and cancel_run() are NOT YET IMPLEMENTED.
  These endpoints require the Delegated Agent Run DocType, which is specified in
  docs/rfcs/huf-remote-agent-federation.md but not yet available.
  Calling these endpoints will raise RemoteAgentNotImplementedError.
"""

import frappe
from frappe import _

from huf.ai.remote_agents import RemoteAgentNotImplementedError

@frappe.whitelist(allow_guest=False)
def list_agents():
    # Only return agents that are enabled for remote delegation
    # Placeholder implementation
    if not frappe.has_permission("Agent", "read"):
        frappe.throw(_("Not permitted"), frappe.PermissionError)

    agents = frappe.get_all("Agent", filters={"disabled": 0}, fields=["name", "agent_name", "description"])
    return {
        "server_name": frappe.local.site,
        "protocol_versions": ["huf-native-v1"],
        "agents": agents
    }

@frappe.whitelist(allow_guest=False)
def get_agent_manifest(agent_name):
    agent = frappe.get_doc("Agent", agent_name)
    if not frappe.has_permission("Agent", "read", doc=agent):
        frappe.throw(_("Not permitted"), frappe.PermissionError)

    return {
        "id": agent.name,
        "name": agent.agent_name,
        "description": agent.description,
        "input_modes": ["text/markdown", "application/json"],
        "output_modes": ["text/markdown", "application/json"],
        "capabilities": ["chat"],
        "stateful": True,
        "long_running": True,
        # V1 does not support streaming; deferred to V2 per RFC §4.2.
        "streaming": False
    }

@frappe.whitelist(allow_guest=False)
def create_run(agent_id, prompt, session_id=None, parameters=None):
    raise RemoteAgentNotImplementedError(
        "This endpoint is not implemented. Remote run lifecycle requires the "
        "Delegated Agent Run doctype which does not exist yet. "
        "See docs/rfcs/huf-remote-agent-federation.md."
    )

@frappe.whitelist(allow_guest=False)
def get_run(run_id):
    raise RemoteAgentNotImplementedError(
        "This endpoint is not implemented. Remote run lifecycle requires the "
        "Delegated Agent Run doctype which does not exist yet. "
        "See docs/rfcs/huf-remote-agent-federation.md."
    )

@frappe.whitelist(allow_guest=False)
def get_run_events(run_id, cursor=None):
    raise RemoteAgentNotImplementedError(
        "This endpoint is not implemented. Remote run lifecycle requires the "
        "Delegated Agent Run doctype which does not exist yet. "
        "See docs/rfcs/huf-remote-agent-federation.md."
    )

@frappe.whitelist(allow_guest=False)
def cancel_run(run_id):
    raise RemoteAgentNotImplementedError(
        "This endpoint is not implemented. Remote run lifecycle requires the "
        "Delegated Agent Run doctype which does not exist yet. "
        "See docs/rfcs/huf-remote-agent-federation.md."
    )
