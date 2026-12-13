"""
Self-approval guard for parked SSH commands.

The guard in ``Agent Execution Approval`` keys off ``requested_by``, so the SSH
dispatcher must record the acting user on the approval it creates. These tests
go through ``run_ssh_command`` itself; no network access happens because the
command parks behind the approval and the enqueue is mocked.

Run with: bench --site <site> run-tests --app huf --module huf.ai.tests.test_ssh_approval_requester
"""
import unittest
from unittest.mock import patch

import frappe

from huf.ai.tools.ssh_execution import clear_pending_execution, run_ssh_command
from huf.huf.doctype.agent_execution_approval.agent_execution_approval import (
	approve_execution,
	reject_execution,
)
from huf.install import create_huf_roles


class TestSSHApprovalRequester(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		create_huf_roles()

	def setUp(self):
		frappe.set_user("Administrator")
		self._created = []
		self._approvals = []
		self._calls = []
		self._allow_self_approval = frappe.db.get_single_value("Agent Settings", "allow_self_approval")
		self._set_self_approval(0)
		# Huf Manager holds both ssh.run and ssh.approve: the case the guard exists for.
		self.requester = self._insert(
			{
				"doctype": "User",
				"email": f"huf-ssh-req-{frappe.generate_hash(length=10)}@example.com",
				"first_name": "SSHRequester",
				"send_welcome_email": 0,
				"roles": [{"role": "Huf Manager"}],
			}
		)

	def tearDown(self):
		frappe.set_user("Administrator")
		self._set_self_approval(self._allow_self_approval or 0)
		for name in self._approvals:
			clear_pending_execution(name)
			self._delete("Agent Execution Approval", name)
		for name in self._calls:
			self._delete("Agent Tool Call", name)
		for doctype, name in reversed(self._created):
			self._delete(doctype, name)
		frappe.db.commit()

	def _delete(self, doctype, name):
		try:
			frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)
		except Exception:
			pass

	def _set_self_approval(self, value):
		frappe.db.set_single_value("Agent Settings", "allow_self_approval", value)

	def _insert(self, values):
		doc = frappe.get_doc(values)
		doc.insert(ignore_permissions=True)
		self._created.append((doc.doctype, doc.name))
		return doc.name

	def _park_command(self):
		"""Dispatch an SSH command as ``self.requester``; return the Pending approval name."""
		suffix = frappe.generate_hash(length=8)
		provider = self._insert(
			{
				"doctype": "AI Provider",
				"provider_name": f"SSHApproval{suffix}",
				"api_key": "test-key-not-used",
				"provider_brand": "openai",
			}
		)
		model = self._insert(
			{"doctype": "AI Model", "model_name": f"ssh-approval-model-{suffix}", "provider": provider}
		)
		connection = self._insert(
			{
				"doctype": "SSH Connection",
				"display_name": f"ssh-approval-{suffix}",
				"enabled": 1,
				"host": "example.com",
				"port": 22,
				"username": "ubuntu",
				"auth_method": "Password",
				"password": "secret-pass",
				"host_key_fingerprint": "SHA256:testfingerprint",
				"host_key_type": "ssh-ed25519",
			}
		)
		agent = self._insert(
			{
				"doctype": "Agent",
				"agent_name": f"ssh-approval-agent-{suffix}",
				"instructions": "Test SSH approval agent",
				"provider": provider,
				"model": model,
				"allow_ssh": 1,
				"ssh_connections": [{"ssh_connection": connection}],
			}
		)

		frappe.set_user(self.requester)
		result = run_ssh_command(connection, "echo hi", agent_doc=agent)
		self.assertEqual(result["status"], "Pending Approval")
		self.assertEqual(frappe.session.user, self.requester)
		self._calls.append(result["agent_tool_call"])
		self._approvals.append(result["approval"])
		return result["approval"]

	def _status(self, approval):
		return frappe.db.get_value("Agent Execution Approval", approval, "status")

	def test_approval_records_the_acting_user(self):
		approval = self._park_command()
		self.assertEqual(
			frappe.db.get_value("Agent Execution Approval", approval, "requested_by"), self.requester
		)

	def test_requester_cannot_approve_or_reject_own_command(self):
		approval = self._park_command()
		with patch("huf.ai.tools.ssh_execution.enqueue_execution") as enqueue:
			with self.assertRaises(frappe.PermissionError):
				approve_execution(approval)
			with self.assertRaises(frappe.PermissionError):
				reject_execution(approval)
		enqueue.assert_not_called()
		self.assertEqual(self._status(approval), "Pending")

	def test_allow_self_approval_lets_requester_approve(self):
		approval = self._park_command()
		self._set_self_approval(1)
		with patch("huf.ai.tools.ssh_execution.enqueue_execution") as enqueue:
			approve_execution(approval)
		enqueue.assert_called_once()
		self.assertEqual(enqueue.call_args.kwargs.get("acting_user"), self.requester)
		self.assertEqual(self._status(approval), "Approved")
