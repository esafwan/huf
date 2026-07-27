# Copyright (c) 2026, Huf and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

import base64
import hashlib
import socket

import paramiko

from huf.ai.tools.ssh_keys import load_private_key_with_optional_certificate

_PASSWORD_FIELDS = (
	"password",
	"private_key",
	"private_key_passphrase",
	"ssh_certificate",
	"bastion_private_key",
	"bastion_private_key_passphrase",
	"bastion_ssh_certificate",
)


class SSHConnection(Document):
	def validate(self):
		self._preserve_existing_blank_passwords()
		self._validate_auth_fields()
		self._validate_host_fields()

	def has_permission(self, permission_type=None, verbose=False):
		from huf.permissions import has_capability

		user = frappe.session.user
		if "System Manager" in frappe.get_roles(user):
			return True

		if permission_type in ("create", "write", "save", "delete"):
			return has_capability(user, "ssh_connection.manage")

		return True

	def _preserve_existing_blank_passwords(self):
		if self.is_new():
			return

		ignored = list(getattr(self.flags, "ignore_save_passwords", []) or [])
		for fieldname in _PASSWORD_FIELDS:
			if self.get(fieldname):
				continue
			if self.get_password(fieldname, raise_exception=False):
				ignored.append(fieldname)

		if ignored:
			self.flags.ignore_save_passwords = list(dict.fromkeys(ignored))

	def _validate_auth_fields(self):
		if self.auth_method == "Password":
			if not (self.password or self.get_password("password", raise_exception=False)):
				frappe.throw(_("Password is required for Password auth."), frappe.ValidationError)
			return

		if self.auth_method == "Private Key":
			if not (self.private_key or self.get_password("private_key", raise_exception=False)):
				frappe.throw(_("Private Key is required for Private Key auth."), frappe.ValidationError)
			return

		frappe.throw(_("Unsupported auth method: {0}").format(self.auth_method), frappe.ValidationError)

	def _validate_host_fields(self):
		if self.port is not None and int(self.port) <= 0:
			frappe.throw(_("Port must be a positive integer."), frappe.ValidationError)
		if not self.use_bastion:
			return
		if not (self.bastion_host or "").strip():
			frappe.throw(_("Bastion Host is required when Use Bastion is enabled."), frappe.ValidationError)
		if not (self.bastion_username or "").strip():
			frappe.throw(_("Bastion Username is required when Use Bastion is enabled."), frappe.ValidationError)
		if self.bastion_port is not None and int(self.bastion_port) <= 0:
			frappe.throw(_("Bastion Port must be a positive integer."), frappe.ValidationError)


def _require_manage_permission(doc: SSHConnection) -> None:
	if not doc.has_permission("write"):
		frappe.throw(_("You do not have permission to manage this SSH connection."), frappe.PermissionError)


def _fingerprint_for_key(server_key) -> str:
	digest = hashlib.sha256(server_key.asbytes()).digest()
	return "SHA256:" + base64.b64encode(digest).decode("ascii").rstrip("=")


def _auth_transport(transport, doc: SSHConnection, *, bastion: bool = False) -> None:
	if not bastion and doc.auth_method == "Password":
		transport.auth_password(
			username=doc.username,
			password=doc.get_password("password"),
		)
		return

	username = doc.bastion_username if bastion else doc.username
	private_key = (
		doc.get_password("bastion_private_key", raise_exception=False)
		if bastion
		else doc.get_password("private_key")
	) or doc.get_password("private_key")
	passphrase = (
		doc.get_password("bastion_private_key_passphrase", raise_exception=False)
		if bastion
		else doc.get_password("private_key_passphrase", raise_exception=False)
	) or doc.get_password("private_key_passphrase", raise_exception=False)
	certificate = (
		doc.get_password("bastion_ssh_certificate", raise_exception=False)
		if bastion
		else doc.get_password("ssh_certificate", raise_exception=False)
	) or doc.get_password("ssh_certificate", raise_exception=False)
	transport.auth_publickey(
		username=username,
		key=load_private_key_with_optional_certificate(private_key, passphrase, certificate),
	)


def _open_raw_transport(sock, timeout: int) -> tuple[paramiko.Transport, str, str]:
	transport = paramiko.Transport(sock)
	transport.banner_timeout = timeout
	transport.handshake_timeout = timeout
	transport.auth_timeout = timeout
	transport.start_client(timeout=timeout)
	server_key = transport.get_remote_server_key()
	return transport, _fingerprint_for_key(server_key), server_key.get_name()


def _open_transport(doc: SSHConnection) -> tuple[paramiko.Transport, str, str, paramiko.Transport | None]:
	timeout = 10
	bastion_transport = None
	if doc.use_bastion:
		bastion_sock = socket.create_connection(
			(doc.bastion_host, int(doc.bastion_port or 22)),
			timeout=timeout,
		)
		bastion_transport, bastion_fingerprint, bastion_host_key_type = _open_raw_transport(
			bastion_sock, timeout
		)
		_auth_transport(bastion_transport, doc, bastion=True)
		if not bastion_transport.is_authenticated():
			bastion_transport.close()
			frappe.throw(_("SSH bastion authentication failed."), frappe.PermissionError)
		direct_sock = bastion_transport.open_channel(
			"direct-tcpip",
			(doc.host, int(doc.port or 22)),
			("127.0.0.1", 0),
			timeout=timeout,
		)
		transport, fingerprint, host_key_type = _open_raw_transport(direct_sock, timeout)
	else:
		sock = socket.create_connection((doc.host, int(doc.port or 22)), timeout=timeout)
		transport, fingerprint, host_key_type = _open_raw_transport(sock, timeout)

	_auth_transport(transport, doc)
	if not transport.is_authenticated():
		transport.close()
		frappe.throw(_("SSH authentication failed."), frappe.PermissionError)

	if doc.use_bastion:
		doc._bastion_test_fingerprint = bastion_fingerprint
		doc._bastion_test_host_key_type = bastion_host_key_type
	return transport, fingerprint, host_key_type, bastion_transport


def _update_test_status(doc: SSHConnection, *, success: bool, error: str | None = None) -> None:
	doc.db_set("last_tested_on", now_datetime(), update_modified=False)
	doc.db_set("last_test_status", "Success" if success else "Failed", update_modified=False)
	doc.db_set("last_error", (error or "")[:140], update_modified=False)


@frappe.whitelist()
def test_ssh_connection(connection_name: str) -> dict:
	doc = frappe.get_doc("SSH Connection", connection_name)
	_require_manage_permission(doc)

	transport = None
	try:
		transport, fingerprint, host_key_type, bastion_transport = _open_transport(doc)
		if doc.host_key_fingerprint and doc.host_key_fingerprint != fingerprint:
			message = _(
				"Host key mismatch. Expected {0}, got {1}."
			).format(doc.host_key_fingerprint, fingerprint)
			_update_test_status(doc, success=False, error=message)
			return {
				"success": False,
				"error": message,
				"fingerprint": fingerprint,
				"host_key_type": host_key_type,
			}
		if doc.use_bastion:
			bastion_fingerprint = getattr(doc, "_bastion_test_fingerprint", None)
			bastion_host_key_type = getattr(doc, "_bastion_test_host_key_type", None)
			if doc.bastion_host_key_fingerprint and doc.bastion_host_key_fingerprint != bastion_fingerprint:
				message = _("Bastion host key mismatch. Expected {0}, got {1}.").format(
					doc.bastion_host_key_fingerprint, bastion_fingerprint
				)
				_update_test_status(doc, success=False, error=message)
				return {
					"success": False,
					"error": message,
					"fingerprint": fingerprint,
					"host_key_type": host_key_type,
					"bastion_fingerprint": bastion_fingerprint,
					"bastion_host_key_type": bastion_host_key_type,
				}
			if doc.bastion_host_key_type and doc.bastion_host_key_type != bastion_host_key_type:
				message = _("Bastion host key type mismatch. Expected {0}, got {1}.").format(
					doc.bastion_host_key_type, bastion_host_key_type
				)
				_update_test_status(doc, success=False, error=message)
				return {
					"success": False,
					"error": message,
					"fingerprint": fingerprint,
					"host_key_type": host_key_type,
					"bastion_fingerprint": bastion_fingerprint,
					"bastion_host_key_type": bastion_host_key_type,
				}

		_update_test_status(doc, success=True)
		result = {
			"success": True,
			"fingerprint": fingerprint,
			"host_key_type": host_key_type,
			"host_key_enrolled": bool(doc.host_key_fingerprint),
		}
		if doc.use_bastion:
			result["bastion_fingerprint"] = getattr(doc, "_bastion_test_fingerprint", None)
			result["bastion_host_key_type"] = getattr(doc, "_bastion_test_host_key_type", None)
			result["bastion_host_key_enrolled"] = bool(doc.bastion_host_key_fingerprint)
		return result
	except Exception as exc:  # noqa: BLE001
		_update_test_status(doc, success=False, error=str(exc))
		return {"success": False, "error": str(exc)}
	finally:
		if transport is not None:
			try:
				transport.close()
			except Exception:
				pass
		if "bastion_transport" in locals() and bastion_transport is not None:
			try:
				bastion_transport.close()
			except Exception:
				pass


@frappe.whitelist()
def enroll_host_key(connection_name: str) -> dict:
	doc = frappe.get_doc("SSH Connection", connection_name)
	_require_manage_permission(doc)

	transport = None
	try:
		transport, fingerprint, host_key_type, bastion_transport = _open_transport(doc)
		doc.db_set("host_key_fingerprint", fingerprint, update_modified=False)
		doc.db_set("host_key_type", host_key_type, update_modified=False)
		if doc.use_bastion:
			doc.db_set(
				"bastion_host_key_fingerprint",
				getattr(doc, "_bastion_test_fingerprint", None),
				update_modified=False,
			)
			doc.db_set(
				"bastion_host_key_type",
				getattr(doc, "_bastion_test_host_key_type", None),
				update_modified=False,
			)
		doc.db_set("host_key_enrolled_by", frappe.session.user, update_modified=False)
		doc.db_set("host_key_enrolled_on", now_datetime(), update_modified=False)
		_update_test_status(doc, success=True)
		result = {
			"success": True,
			"fingerprint": fingerprint,
			"host_key_type": host_key_type,
		}
		if doc.use_bastion:
			result["bastion_fingerprint"] = getattr(doc, "_bastion_test_fingerprint", None)
			result["bastion_host_key_type"] = getattr(doc, "_bastion_test_host_key_type", None)
		return result
	except Exception as exc:  # noqa: BLE001
		_update_test_status(doc, success=False, error=str(exc))
		return {"success": False, "error": str(exc)}
	finally:
		if transport is not None:
			try:
				transport.close()
			except Exception:
				pass
		if "bastion_transport" in locals() and bastion_transport is not None:
			try:
				bastion_transport.close()
			except Exception:
				pass


@frappe.whitelist()
def rotate_ssh_secret(
	connection_name: str,
	auth_method: str,
	password: str | None = None,
	private_key: str | None = None,
	private_key_passphrase: str | None = None,
) -> dict:
	doc = frappe.get_doc("SSH Connection", connection_name)
	_require_manage_permission(doc)

	doc.auth_method = auth_method
	if auth_method == "Password":
		doc.password = password or ""
		doc.private_key = ""
		doc.private_key_passphrase = ""
	else:
		doc.private_key = private_key or ""
		doc.private_key_passphrase = private_key_passphrase or ""
		doc.password = ""
		if "ssh_certificate" in doc.meta.get_valid_columns():
			doc.ssh_certificate = ""

	doc.key_rotated_on = now_datetime()
	doc.save(ignore_permissions=True)
	return {"success": True, "name": doc.name, "auth_method": doc.auth_method}
