# Copyright (c) 2026, Tridz Technologies Pvt Ltd and contributors
# For license information, please see license.txt

"""Backfill target_type='Procedure' on existing Agent Procedure Binding rows."""

import frappe


def execute():
	if not frappe.db.table_exists("Agent Procedure Binding"):
		return
	if not frappe.db.has_column("Agent Procedure Binding", "target_type"):
		return
	frappe.db.sql(
		"""
		UPDATE `tabAgent Procedure Binding`
		SET target_type = 'Procedure'
		WHERE target_type IS NULL OR target_type = ''
		"""
	)
