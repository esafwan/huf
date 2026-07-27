"""SSH key loading helpers shared by connection testing and execution."""

from __future__ import annotations

import io

import frappe
import paramiko


def load_private_key_with_optional_certificate(
	private_key: str,
	passphrase: str | None = None,
	certificate: str | None = None,
):
	"""Load a private key and attach an OpenSSH user certificate when provided."""
	password = passphrase or None
	for key_cls in (
		paramiko.Ed25519Key,
		paramiko.RSAKey,
		paramiko.ECDSAKey,
		paramiko.DSSKey,
	):
		try:
			key = key_cls.from_private_key(io.StringIO(private_key), password=password)
			if certificate:
				key.load_certificate(certificate)
			return key
		except Exception:
			continue
	frappe.throw("Unsupported or invalid private key/certificate pair.", frappe.ValidationError)
