# Copyright (c) 2026, Huf and contributors
# For license information, please see license.txt

"""
Seeds the bundled Huf platform docs (Automations + Gateways) as Knowledge
Sources and attaches them directly (Mandatory) to the Hub Orchestrator's
own ``agent_knowledge``.

This is the Hub-specific sibling of ``huf.huf.erpnext_knowledge_seed``: same
sqlite_fts Knowledge Source + Knowledge Input seeding shape, but where the
ERPNext docs are opt-in (seeded as a Skill with ``auto_load = 0``, attached by
a user to whichever agent they choose), these two sources exist so the Hub
Orchestrator itself is aware of Huf's Automation and Gateway features without
that "how" living in its system prompt. ``huf.ai.agent_integration`` builds a
``knowledge_search`` tool for any agent with at least one ``agent_knowledge``
row (see ``huf.ai.knowledge.tool.create_knowledge_search_tool``), so attaching
these sources is what makes that tool available on the Hub Orchestrator --
no separate tool-registry wiring needed for search itself.

Idempotent, safe to call on every `bench migrate`:
- Knowledge Source: created only if a record with that ``source_name``
  doesn't already exist (never overwritten after creation).
- Knowledge Input: created only if a record with that Knowledge Source +
  file_name combination doesn't already exist yet.
- Hub Orchestrator agent_knowledge row: added only if that knowledge_source
  isn't already attached (existing-site refresh path, same idea as
  ``huf.ai.app_seeding.hub_orchestrator.ensure_hub_orchestrator_instructions``).
"""

import os

import frappe

logger = frappe.logger("huf")

HUB_AGENT_NAME = "Hub Orchestrator"

# One Knowledge Source per topic. Keys match the directory names under
# huf/huf/data/huf_platform_docs/.
SECTIONS = {
	"automations": {
		"source_name": "huf-automations-guide",
		"description": (
			"How Huf Automations work: lifecycle, Triggers, scheduling patterns "
			"(Interval/Cron), Doc Event and Webhook triggers."
		),
	},
	"gateways": {
		"source_name": "huf-gateways-guide",
		"description": (
			"How Huf Gateways work: admission policies, PAIR-XXXX pairing flow, "
			"and per-provider setup steps (WhatsApp, Telegram, Slack, Email, "
			"Google Chat, Microsoft Teams, Instagram, Messenger)."
		),
	},
}


def _data_dir():
	return os.path.join(frappe.get_app_path("huf"), "huf", "data", "huf_platform_docs")


def _ensure_knowledge_source(cfg):
	source_name = cfg["source_name"]
	if frappe.db.exists("Knowledge Source", source_name):
		return
	try:
		frappe.get_doc({
			"doctype": "Knowledge Source",
			"source_name": source_name,
			"description": cfg["description"],
			# sqlite_fts needs no embedding-provider configuration, so this is
			# searchable immediately on any site, including a fresh install with
			# no AI Provider configured yet. Same reasoning as
			# huf.huf.erpnext_knowledge_seed._ensure_knowledge_source.
			"knowledge_type": "sqlite_fts",
			"scope": "Site",
		}).insert(ignore_permissions=True)
	except Exception as e:
		logger.warning(f"Failed to create Knowledge Source '{source_name}': {e!s}")


def _seed_knowledge_inputs_for_section(section_key, cfg):
	source_name = cfg["source_name"]
	if not frappe.db.exists("Knowledge Source", source_name):
		# Knowledge Source seeding failed or hasn't landed yet this pass; skip
		# content for this section rather than creating orphaned inputs.
		return 0

	section_dir = os.path.join(_data_dir(), section_key)
	if not os.path.isdir(section_dir):
		logger.warning(f"Huf platform docs section directory missing: {section_dir}")
		return 0

	existing_file_names = {
		row.file_name
		for row in frappe.get_all(
			"Knowledge Input",
			filters={"knowledge_source": source_name},
			fields=["file_name"],
		)
	}

	created = 0
	for fname in sorted(os.listdir(section_dir)):
		if not fname.endswith(".md"):
			continue
		if fname in existing_file_names:
			continue

		fpath = os.path.join(section_dir, fname)
		try:
			with open(fpath, "r", encoding="utf-8") as f:
				text = f.read()
		except OSError as e:
			logger.warning(f"Failed to read {fpath}: {e!s}")
			continue

		if not text.strip():
			continue

		try:
			doc = frappe.get_doc({
				"doctype": "Knowledge Input",
				"knowledge_source": source_name,
				"input_type": "Text",
				"text": text,
			})
			doc.insert(ignore_permissions=True)
			# file_name isn't a Knowledge Input field for Text inputs (only
			# populated for File inputs by before_save()), so stamp it
			# ourselves as the idempotency key for this loop.
			frappe.db.set_value("Knowledge Input", doc.name, "file_name", fname, update_modified=False)
			created += 1
		except frappe.DuplicateEntryError:
			# Same content hash already exists under this source
			# (Knowledge Input.check_duplicate) -- nothing to do.
			continue
		except Exception as e:
			logger.warning(f"Failed to seed Knowledge Input for {source_name}/{fname}: {e!s}")
			continue

	return created


def ensure_hub_orchestrator_knowledge() -> bool:
	"""Attach the platform-docs Knowledge Sources to Hub Orchestrator, idempotently.

	Unlike the ERPNext docs (opt-in Skill, never auto-attached), these two
	sources are meant to always be available to the Hub Orchestrator, so they
	are added directly to its ``agent_knowledge`` as Mandatory rows. Returns
	True if any row was added (existing-site refresh path, called from
	``create_hub_orchestrator_agent`` the same way
	``ensure_hub_orchestrator_instructions`` refreshes the prompt).
	"""
	if not frappe.db.exists("Agent", HUB_AGENT_NAME):
		return False

	agent = frappe.get_doc("Agent", HUB_AGENT_NAME)
	existing = {row.knowledge_source for row in agent.get("agent_knowledge") or []}

	added = False
	for cfg in SECTIONS.values():
		source_name = cfg["source_name"]
		if source_name in existing:
			continue
		if not frappe.db.exists("Knowledge Source", source_name):
			# Source not seeded yet this pass -- seed_hub_platform_knowledge()
			# always seeds sources before calling this, but guard anyway so a
			# direct call never attaches a dangling reference.
			continue
		agent.append("agent_knowledge", {
			"knowledge_source": source_name,
			"mode": "Mandatory",
			"max_chunks": 6,
			"token_budget": 3000,
			"description": cfg["description"],
		})
		added = True

	if not added:
		return False

	agent.flags.ignore_mandatory = True
	agent.save(ignore_permissions=True)
	logger.info("Hub Orchestrator platform-docs knowledge sources attached.")
	return True


def seed_hub_platform_knowledge():
	"""
	Idempotent entry point, wired to `after_migrate` in install.py.

	Ensures, per section (automations/gateways):
	  1. One Knowledge Source (sqlite_fts).
	  2. One Knowledge Input per bundled markdown file under that section,
	     which Knowledge Input's own after_insert hook chunks and indexes.
	Then attaches both sources directly to Hub Orchestrator's agent_knowledge
	(Mandatory) so knowledge_search becomes available to it automatically.
	Safe to call on every `bench migrate`.
	"""
	if not os.path.isdir(_data_dir()):
		logger.warning(f"Huf platform docs data directory not found, skipping seed: {_data_dir()}")
		return

	total_created = 0
	for section_key, cfg in SECTIONS.items():
		_ensure_knowledge_source(cfg)
		total_created += _seed_knowledge_inputs_for_section(section_key, cfg)

	if total_created:
		frappe.db.commit()
		logger.info(f"Seeded {total_created} new Huf platform docs Knowledge Input record(s)")

	try:
		ensure_hub_orchestrator_knowledge()
	except Exception as e:
		logger.warning(f"Failed to attach platform-docs knowledge to Hub Orchestrator: {e!s}")
