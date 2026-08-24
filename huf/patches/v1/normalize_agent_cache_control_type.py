import frappe


def execute():
	"""Normalize cache_control_type on Agent rows.

	The cache_control_type field is a Select with options "ephemeral" and "auto".
	A frontend bug persisted empty string "" for agents created before the fix.
	Additionally, "auto" is not a valid cache-control type for providers that
	actually consume this field (Anthropic and Bedrock accept only "ephemeral").

	This patch normalizes all problematic values to 'ephemeral':
	- NULL or empty string "" -> 'ephemeral'
	- 'auto' -> 'ephemeral'
	"""
	if not frappe.db.has_column("Agent", "cache_control_type"):
		return

	frappe.db.sql(
		"""
		UPDATE `tabAgent`
		SET cache_control_type = 'ephemeral'
		WHERE cache_control_type IS NULL
		   OR cache_control_type = ''
		   OR cache_control_type = 'auto'
		"""
	)
	frappe.db.commit()
