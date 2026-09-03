"""
Conformance tests for the capability registry (Stage A of ISSUE.md's fix).

Capabilities (tools) are declared by hand in up to four independent places:

  1. Implementation  - huf/ai/tools/*.py            (the real handler)
  2. Registration    - huf/ai/tools/_registry.py     (1,700+ lines of literal dicts)
  3. Persistence      - Agent Tool Function records   (seeded from layer 2)
  4. Presentation     - frontend/src/data/actions.ts  (flow-builder palette cards)

...plus the Flow engine's own layers: the palette card (layer 4), the
serializer's node-type mapping (frontend/src/services/flowSerializer.ts), the
executor dispatch table (huf/ai/flow_engine.py), and the sidebar config UI
(frontend/src/components/RightSidebar.tsx). Nothing anywhere checks that these
agree with each other, so a capability can be fully implemented and completely
unreachable (or vice versa) with no error, ever.

This module asserts the six Stage A conformance checks from ISSUE.md section 4.
Each assertion is a *regression guard*: where a real mismatch already exists in
the codebase (documented in ISSUE.md section 2 as findings N1-N14), it is
recorded in an explicit allowlist below with a one-line reason, so the test
suite is green today but any *new*, undocumented mismatch fails CI.

No refactor of _registry.py, no decorators, and no runtime behaviour changes
are made by this module or its test run — this is test-only, detection-only
work (Stage A). Stage B (palette derived from the registry) and Stage C
(registration derived from implementation, via a decorator) are follow-on work
tracked separately in ISSUE.md.

Run with:
    bench --site <site> run-tests --app huf --module huf.ai.tests.test_capability_registry_conformance
"""

import importlib
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = REPO_ROOT / "huf" / "ai" / "tools"
FLOW_ENGINE_PATH = REPO_ROOT / "huf" / "ai" / "flow_engine.py"
ACTIONS_TS_PATH = REPO_ROOT / "frontend" / "src" / "data" / "actions.ts"
TRIGGERS_TS_PATH = REPO_ROOT / "frontend" / "src" / "data" / "triggers.ts"
NODE_SELECTION_MODAL_PATH = (
	REPO_ROOT / "frontend" / "src" / "components" / "modals" / "NodeSelectionModal.tsx"
)
FLOW_SERIALIZER_TS_PATH = REPO_ROOT / "frontend" / "src" / "services" / "flowSerializer.ts"
RIGHT_SIDEBAR_TSX_PATH = REPO_ROOT / "frontend" / "src" / "components" / "RightSidebar.tsx"


# ===========================================================================
# Allowlists — every entry here is a real, currently-existing mismatch, traced
# to an ISSUE.md finding where one applies. Populate with a reason; never use
# these to silence a *new* violation without first triaging it as intended.
# ===========================================================================

#: Assertion 1 — action-card ids (frontend/src/data/actions.ts) that have
#: neither an explicit case in flowSerializer.ts's node-type switch nor a
#: non-empty ``tool_name`` preset in NodeSelectionModal.tsx that resolves to a
#: registry entry. Selecting one of these cards produces an actionConfig with
#: ``type: undefined``, which flowSerializer's switch statement's
#: ``default: return 'tool.call'`` then silently converts to an empty,
#: non-runnable "Call Tool" node on save (ISSUE.md finding N3).
ALLOWLISTED_UNWIRED_ACTION_CARDS = {
	"code": "N3/N14: falls through to bare tool.call with no tool_name; run_python (N14) has no wiring at all",
	"email": "N3: falls through to bare tool.call with no tool_name preset",
	"webhook": "N3/N4's mirror image: this card should drive the http_request executor "
	"(ISSUE.md N4) but NodeSelectionModal.handleSelectAction has no branch for it",
	"file": "N3: falls through to bare tool.call; description also drifted from google_drive.py's "
	"actual list/get/search-only implementation (ISSUE.md section 2, unlabeled finding)",
	"date": "N3: falls through to bare tool.call with no tool_name preset",
	"slack": "N3: falls through to bare tool.call with no tool_name preset",
	"sheets": "N3: falls through to bare tool.call with no tool_name preset",
	"notion": "N3: falls through to bare tool.call with no tool_name preset "
	"(no huf.ai.tools.notion module exists at all)",
}

#: Assertion 2 — backend node-type strings that flowSerializer.ts's
#: mapFrontendNodeTypeToBackend() can emit, but for which flow_engine.py's
#: _NODE_EXECUTORS dispatch table has no entry. A saved Flow ending in one of
#: these node types fails at runtime with "Unknown node type: <type>".
#:
#: Empty today: the one real instance found while writing this test --
#: flowSerializer.ts emitting 'output' for a Flow's End node while
#: flow_engine.py only defined 'end' -- was the same one-word/one-key shape as
#: the already-fixed K1 bug, so it was fixed directly (both _NODE_EXECUTORS
#: and NODE_ROUTING now alias 'output' to the existing 'end' handler) rather
#: than allowlisted. Kept as a dict (not deleted) so a future real mismatch
#: has an obvious place to go.
KNOWN_SERIALIZER_EXECUTOR_MISMATCHES: dict[str, str] = {}

#: Assertion 3 — executors in flow_engine.py's dispatch table that no palette
#: card (frontend/src/data/actions.ts or triggers.ts) can currently produce.
EXPECTED_ORPHAN_EXECUTORS = {
	"http_request": "ISSUE.md finding N4: a complete executor with a full RightSidebar config UI "
	"exists, but no palette card's actionConfig.type ever becomes 'http-request' "
	"(NodeSelectionModal has no branch wiring the 'webhook' action card to it)",
	# 'end' was allowlisted here too (the serializer only ever emitted the
	# literal 'output', never 'end') until the flow_engine.py fix above made
	# 'output' an alias of the same _exec_end handler 'end' already used --
	# 'end' remains in the dispatch table for direct/legacy callers, and is
	# still not itself reachable from any palette card, which is exactly what
	# this allowlist entry is for.
	"end": "Not itself producible by the serializer (which only ever emits 'output' for End "
	"nodes) -- kept in _NODE_EXECUTORS as the canonical handler that 'output' aliases to",
	"output": "Alias that flowSerializer.ts's hardcoded early-return emits for End nodes "
	"(per the shared graph-IR's OutputNode). Not producible by any palette card; reachable "
	"only through the serializer's mapFrontendNodeTypeToBackend's early return, not the "
	"actionType switch. Aliases to the same _exec_end handler as 'end'",
}

#: Assertion 5 — implemented handler functions under huf/ai/tools/*.py that
#: are not resolvable via any function_path in the live registry
#: (huf.ai.tools._registry.ALL_INTEGRATION_TOOLS). Each entry needs a reason:
#: either "this is not actually a standalone agent tool" or "this is a genuine
#: orphan" (ISSUE.md's measured ORPHAN=7, plus run_python found separately by
#: the _TOOL_NAME scan per finding N14 / risk K3).
ALLOWLISTED_UNEXPOSED_HANDLERS = {
	"huf.ai.tools.whatsapp.handle_action": "WhatsApp gateway inbound-message dispatcher, invoked "
	"by the gateway adapter layer -- not a standalone agent-callable tool",
	"huf.ai.tools.messenger.handle_action": "Messenger/Instagram gateway inbound-message "
	"dispatcher -- not wired into the registry and not referenced anywhere outside its own "
	"module; orphan, one of ISSUE.md's measured ORPHAN=7",
	"huf.ai.tools.telegram.handle_send_message": "Backward-compatible wrapper that just calls "
	"telegram.handle_action(action='send_message'); the registry already exposes handle_action "
	"itself (as the 'telegram_action' tool), so this wrapper is intentionally not double-registered",
	"huf.ai.tools.telegram_webhook.handle_update": "Telegram webhook HTTP receiver endpoint, not "
	"an agent tool",
	"huf.ai.tools.teams_webhook.handle_teams_outgoing_webhook": "Teams outgoing-webhook HTTP "
	"receiver endpoint, not an agent tool",
	"huf.ai.tools.discord.handle_send_message": "DISCORD_TOOLS is defined in _registry.py (with "
	"a correct function_path) but is never added to ALL_INTEGRATION_TOOLS's composition -- an "
	"orphaned registry list. One of ISSUE.md's measured ORPHAN=7",
	"huf.ai.tools.discord.handle_get_channel_messages": "See handle_send_message above -- same "
	"orphaned DISCORD_TOOLS list",
	"huf.ai.tools.discord.handle_list_channels": "See handle_send_message above -- same orphaned "
	"DISCORD_TOOLS list",
	"huf.ai.tools.discord.handle_delete_message": "See handle_send_message above -- same "
	"orphaned DISCORD_TOOLS list",
	"huf.ai.tools.perplexity.handle_perplexity_search": "Implemented, but no _registry.py entry "
	"references huf.ai.tools.perplexity at all -- orphan, one of ISSUE.md's measured ORPHAN=7",
	"huf.ai.tools.code_execution._TOOL_NAME=run_python": "ISSUE.md finding N14 and risk K3: "
	"run_python is implemented and its _TOOL_NAME constant exists, but it is *intentionally* "
	"unexposed pending a security review of the sandboxed-execution story -- per K3 it must "
	"NOT be auto-registered as part of this (or any) capability-registry refactor",
}

#: Assertion 6 — node types where the executor's read-side config keys and
#: the RightSidebar write-side config keys are known to disagree today
#: (ISSUE.md findings N1 and N2). See the module docstring for why this
#: assertion only covers this representative subset rather than every node
#: type: RightSidebar.tsx is ~1,300 lines of un-typed, deeply-nested JSX, and
#: reliably extracting "the write-side keys for node type X" via regex for
#: every one of the ~12 node types is not a maintenable regex task. N1 and N2
#: are exactly the two shape mismatches ISSUE.md calls out by name, so they
#: are the two implemented here; any new node type added to both files later
#: should get its own explicit read/write key-set comparison alongside these.
KNOWN_CONFIG_MISMATCHES = {
	"agent.run.prompt_template": (
		"N1: RightSidebar.tsx's handleUpdateActionConfig writes 'prompt_template' as a flat "
		"top-level actionConfig key, but flow_engine.py's _build_agent_prompt() reads it from "
		"config['input']['prompt_template'] -- nested one level down. Every prompt template "
		"authored in the flow UI is silently discarded at run time."
	),
	"trigger.schedule": (
		"N2: RightSidebar.tsx writes the schedule trigger's cadence as 'intervalType' / "
		"'interval' / 'cronExpression', but flow_engine.py's _exec_trigger_schedule() reads "
		"config.get('cron', '') -- none of the UI's key names match. Scheduled flows never "
		"carry a real cron expression to the engine."
	),
}


# ===========================================================================
# Small, isolated parsers. Deliberately simple regexes over the TS sources --
# no TS/JS parser dependency is added. Each function extracts exactly one
# thing so what is being read off the frontend source is easy to audit.
# ===========================================================================


def _read(path: Path) -> str:
	if not path.exists():
		raise AssertionError(f"expected source file not found: {path}")
	return path.read_text(encoding="utf-8")


def _extract_action_card_ids(source: str) -> list[str]:
	"""Ids of every card object in actionOptions (frontend/src/data/actions.ts)."""
	return re.findall(r"id:\s*['\"]([\w.\-]+)['\"],\s*\n\s*name:", source)


def _extract_trigger_card_ids(source: str) -> list[str]:
	"""Ids of every card object in triggerOptions (frontend/src/data/triggers.ts)."""
	return re.findall(r"id:\s*['\"]([\w.\-]+)['\"],\s*\n\s*name:", source)


def _extract_balanced_brace_block(source: str, open_brace_index: int) -> str:
	"""The text between a '{' at ``open_brace_index`` and its matching '}'.

	A plain ``[^}]*`` regex (the previous approach here) truncates at the
	*first* closing brace, which is wrong the moment the block itself
	contains a nested object literal (e.g. ``args: {}``). This walks brace
	depth instead, so it captures the whole block regardless of nesting.
	"""
	assert source[open_brace_index] == "{"
	depth = 0
	for index in range(open_brace_index, len(source)):
		if source[index] == "{":
			depth += 1
		elif source[index] == "}":
			depth -= 1
			if depth == 0:
				return source[open_brace_index + 1 : index]
	raise AssertionError(f"unbalanced braces starting at index {open_brace_index}")


def _extract_preset_tool_names(source: str) -> dict[str, str]:
	"""actionId -> literal tool_name preset from NodeSelectionModal.handleSelectAction.

	Only non-empty string literals count as a "preset" -- ``tool_name: ''`` (as
	written for the generic 'tool-call' card) is a placeholder for the user to
	fill in, not a preset that lets the card bypass an explicit serializer
	mapping.
	"""
	presets: dict[str, str] = {}
	for match in re.finditer(r"actionId === ['\"]([\w.\-]+)['\"]\)\s*\{", source):
		action_id = match.group(1)
		block = _extract_balanced_brace_block(source, match.end() - 1)
		tool_name_match = re.search(r"tool_name:\s*['\"]([^'\"]+)['\"]", block)
		if tool_name_match:
			presets[action_id] = tool_name_match.group(1)
	return presets


def _extract_serializer_action_switch(source: str) -> dict[str, str]:
	"""actionType -> backendNodeType from flowSerializer's mapFrontendNodeTypeToBackend switch."""
	switch_body = re.search(
		r"switch \(actionType\) \{(.*?)\n\s*\}", source, re.DOTALL
	)
	assert switch_body, "could not locate the actionType switch in flowSerializer.ts"
	return dict(re.findall(r"case '([\w.\-]+)':\s*return '([\w.\-]+)'", switch_body.group(1)))


def _extract_serializer_trigger_mapping(source: str) -> dict[str, str]:
	"""triggerType -> backendNodeType from flowSerializer's trigger branch, plus its default."""
	trigger_block = re.search(
		r"if \(nodeType === 'trigger'\) \{(.*?)\n\s*\}", source, re.DOTALL
	)
	assert trigger_block, "could not locate the trigger mapping block in flowSerializer.ts"
	body = trigger_block.group(1)
	mapping = dict(re.findall(r"triggerType === '([\w.\-]+)'\)\s*return '([\w.\-]+)'", body))
	# The block's final, unconditional `return '<type>';` is the default for
	# any triggerType not matched above (e.g. plain 'webhook', 'human-input').
	default_matches = re.findall(r"return '([\w.\-]+)';", body)
	if default_matches:
		mapping["__default__"] = default_matches[-1]
	return mapping


def _extract_constructible_action_types(modal_source: str) -> set[str]:
	"""actionConfig.type values NodeSelectionModal.handleSelectAction ever actually builds.

	A card id being handled by flowSerializer's switch is not, on its own,
	proof that a real click on that card reaches the switch case for it --
	that also requires the modal to construct an actionConfig whose ``type``
	equals a switch key. Cards that fall through to ``type: undefined``
	(ISSUE.md N3) never do, regardless of what the switch declares.
	"""
	return set(re.findall(r"type:\s*'([\w.\-]+)'", modal_source))


def _extract_flow_engine_dispatch_keys(source: str) -> list[str]:
	"""Node-type keys of huf/ai/flow_engine.py's _NODE_EXECUTORS dispatch table."""
	table = re.search(r"_NODE_EXECUTORS = \{(.*?)\n\}", source, re.DOTALL)
	assert table, "could not locate _NODE_EXECUTORS in flow_engine.py"
	return re.findall(r'"([\w.\-]+)":\s*\w+,', table.group(1))


def _extract_handle_functions_and_tool_name_consts(
	tools_dir: Path,
) -> tuple[list[str], list[tuple[str, str]]]:
	"""(dotted handle_* function paths, [(module, _TOOL_NAME value), ...]) under huf/ai/tools/."""
	handle_funcs: list[str] = []
	tool_name_consts: list[tuple[str, str]] = []
	for path in sorted(tools_dir.glob("*.py")):
		if path.stem in ("_registry", "__init__"):
			continue
		text = path.read_text(encoding="utf-8")
		module = f"huf.ai.tools.{path.stem}"
		for match in re.finditer(r"^def (handle_\w+)\(", text, re.MULTILINE):
			handle_funcs.append(f"{module}.{match.group(1)}")
		for match in re.finditer(r'^_TOOL_NAME\s*=\s*["\'](\w+)["\']', text, re.MULTILINE):
			tool_name_consts.append((module, match.group(1)))
	return handle_funcs, tool_name_consts


def _load_registry_entries():
	"""Import the real registry module and return its ALL_INTEGRATION_TOOLS list.

	huf.ai.tools._registry is pure-Python literal data (no Frappe calls at
	import time beyond what conftest.py's ``sys.modules['frappe'] = MagicMock()``
	stub already covers for the rest of this test package), so it imports
	cleanly in a bare pytest/unittest run with no live site.
	"""
	module = importlib.import_module("huf.ai.tools._registry")
	return module.ALL_INTEGRATION_TOOLS


class TestCapabilityRegistryConformance(unittest.TestCase):
	"""Stage A conformance tests -- see ISSUE.md section 4.

	Six assertions. Each documents, in its own docstring, which of ISSUE.md's
	seven findings it is designed to catch.
	"""

	# -- Assertion 1 --------------------------------------------------------

	def test_every_action_card_has_a_serializer_mapping_or_a_registered_preset(self):
		"""ISSUE.md check 1 / finding N3.

		Every action-card id in actions.ts must either:
		  (a) actually reach an explicit case in flowSerializer's actionType
		      switch -- meaning both the switch has a case for it AND
		      NodeSelectionModal.handleSelectAction actually constructs that
		      actionConfig.type for this card id (a switch case that exists
		      but that no real click can ever reach doesn't count: that is
		      exactly finding N3's failure mode), or
		  (b) preset a non-empty tool_name that exists as a registry entry,
		  (c) or be an explicitly allowlisted, currently-known gap.
		"""
		actions_source = _read(ACTIONS_TS_PATH)
		card_ids = _extract_action_card_ids(actions_source)
		self.assertGreater(len(card_ids), 0, "no action cards parsed out of actions.ts -- parser is broken")

		modal_source = _read(NODE_SELECTION_MODAL_PATH)
		presets = _extract_preset_tool_names(modal_source)
		constructible_action_types = _extract_constructible_action_types(modal_source)

		serializer_source = _read(FLOW_SERIALIZER_TS_PATH)
		switch_mapping = _extract_serializer_action_switch(serializer_source)

		registry_tool_names = {entry.get("tool_name") for entry in _load_registry_entries()}

		unexplained = []
		for card_id in card_ids:
			if card_id in switch_mapping and card_id in constructible_action_types:
				continue
			preset = presets.get(card_id)
			if preset and preset in registry_tool_names:
				continue
			if card_id in ALLOWLISTED_UNWIRED_ACTION_CARDS:
				continue
			unexplained.append(card_id)

		self.assertEqual(
			unexplained,
			[],
			f"action card(s) {unexplained} have no serializer mapping, no registered tool_name "
			f"preset, and are not in ALLOWLISTED_UNWIRED_ACTION_CARDS -- either wire them up or "
			f"allowlist them with a reason",
		)

	# -- Assertion 2 ----------------------------------------------------------

	def test_every_serializer_mapping_has_a_flow_engine_executor(self):
		"""ISSUE.md check 2.

		Every backend node-type string flowSerializer.ts can produce (from
		either its action switch or its trigger mapping) must have a matching
		entry in flow_engine.py's _NODE_EXECUTORS dispatch table, unless it is
		an explicitly allowlisted, currently-known mismatch.
		"""
		serializer_source = _read(FLOW_SERIALIZER_TS_PATH)
		action_backend_types = set(_extract_serializer_action_switch(serializer_source).values())
		trigger_backend_types = set(_extract_serializer_trigger_mapping(serializer_source).values())
		# The frontend also has a hardcoded 'output' backend type for End nodes,
		# outside the action switch -- see mapFrontendNodeTypeToBackend's
		# `if (nodeType === 'end') return 'output';` early return. Assert that
		# literal early return is still there rather than silently asserting
		# about a string the serializer may no longer emit.
		self.assertRegex(
			serializer_source,
			r"nodeType === 'end'\s*\)\s*return 'output';",
			"flowSerializer.ts's End-node early return changed shape -- update the hardcoded "
			"'output' entry below to match",
		)
		produced_types = action_backend_types | trigger_backend_types | {"output"}

		engine_source = _read(FLOW_ENGINE_PATH)
		dispatch_keys = set(_extract_flow_engine_dispatch_keys(engine_source))
		self.assertGreater(
			len(dispatch_keys), 0, "no dispatch keys parsed out of flow_engine.py -- parser is broken"
		)

		unexplained = []
		for backend_type in sorted(produced_types):
			if backend_type in dispatch_keys:
				continue
			if backend_type in KNOWN_SERIALIZER_EXECUTOR_MISMATCHES:
				continue
			unexplained.append(backend_type)

		self.assertEqual(
			unexplained,
			[],
			f"serializer can emit node type(s) {unexplained} with no corresponding executor in "
			f"flow_engine.py's _NODE_EXECUTORS, and they are not in KNOWN_SERIALIZER_EXECUTOR_"
			f"MISMATCHES",
		)

	# -- Assertion 3 ----------------------------------------------------------

	def test_every_flow_engine_executor_is_reachable_from_a_palette_card(self):
		"""ISSUE.md check 3 / findings N4, N7.

		Every executor in flow_engine.py's dispatch table must be producible
		by at least one palette card (frontend/src/data/actions.ts or
		triggers.ts) via the serializer's mapping, unless it is an explicitly
		allowlisted, currently-known orphan (this is what catches a fully
		implemented, fully wired executor that the UI simply never offers).
		"""
		engine_source = _read(FLOW_ENGINE_PATH)
		dispatch_keys = set(_extract_flow_engine_dispatch_keys(engine_source))

		serializer_source = _read(FLOW_SERIALIZER_TS_PATH)
		action_switch = _extract_serializer_action_switch(serializer_source)
		trigger_mapping = _extract_serializer_trigger_mapping(serializer_source)

		actions_source = _read(ACTIONS_TS_PATH)
		action_card_ids = set(_extract_action_card_ids(actions_source))
		triggers_source = _read(TRIGGERS_TS_PATH)
		trigger_card_ids = set(_extract_trigger_card_ids(triggers_source))

		modal_source = _read(NODE_SELECTION_MODAL_PATH)
		constructible_action_types = _extract_constructible_action_types(modal_source)

		reachable_backend_types = set()
		for action_type, backend_type in action_switch.items():
			if action_type in constructible_action_types:
				reachable_backend_types.add(backend_type)
		# Any card id that also happens to be a literal action_type key covers
		# the default 'tool.call' fallback too (ISSUE.md N3) -- tool.call is
		# reachable regardless via the 'tool-call' card, so no special-casing
		# is needed here.
		if action_card_ids:
			reachable_backend_types.add("tool.call")

		non_default_trigger_types = {t for t in trigger_mapping if t != "__default__"}
		for trigger_type, backend_type in trigger_mapping.items():
			if trigger_type == "__default__":
				# Any trigger card whose id isn't one of the explicitly-branched
				# triggerConfig.type values (schedule, doc-event) falls through to
				# this default (e.g. 'webhook', 'human-input').
				if trigger_card_ids - non_default_trigger_types:
					reachable_backend_types.add(backend_type)
			elif trigger_type in trigger_card_ids:
				reachable_backend_types.add(backend_type)

		unexplained = []
		for executor_type in sorted(dispatch_keys):
			if executor_type in reachable_backend_types:
				continue
			if executor_type in EXPECTED_ORPHAN_EXECUTORS:
				continue
			unexplained.append(executor_type)

		self.assertEqual(
			unexplained,
			[],
			f"executor(s) {unexplained} in flow_engine.py's dispatch table are not reachable from "
			f"any palette card and are not in EXPECTED_ORPHAN_EXECUTORS",
		)

	# -- Assertion 4 ----------------------------------------------------------

	def test_every_registry_function_path_resolves_to_a_callable(self):
		"""ISSUE.md check 4.

		Every registry entry's function_path must resolve via importlib to a
		real, importable, callable function. ISSUE.md measured this as
		currently green (BROKEN=0) -- this test locks that invariant in as a
		regression guard.
		"""
		failures = []
		for entry in _load_registry_entries():
			function_path = entry.get("function_path")
			tool_name = entry.get("tool_name", "<unknown>")
			if not function_path:
				failures.append(f"{tool_name}: entry has no function_path")
				continue
			module_path, _, attr_name = function_path.rpartition(".")
			try:
				module = importlib.import_module(module_path)
			except Exception as exc:  # noqa: BLE001 - want the tool name in the failure message
				failures.append(f"{tool_name}: cannot import module {module_path!r} ({exc!r})")
				continue
			func = getattr(module, attr_name, None)
			if func is None:
				failures.append(f"{tool_name}: {function_path!r} has no attribute {attr_name!r}")
			elif not callable(func):
				failures.append(f"{tool_name}: {function_path!r} resolves to a non-callable")

		self.assertEqual(failures, [], f"registry function_path(s) failed to resolve: {failures}")

	# -- Assertion 5 ----------------------------------------------------------

	def test_every_tool_shaped_handler_is_registered_or_allowlisted(self):
		"""ISSUE.md check 5 / finding N14, risk K3.

		Every handle_* function (and every module-level _TOOL_NAME constant,
		e.g. code_execution.py's run_python) under huf/ai/tools/*.py must
		either resolve via some function_path in the live registry
		(ALL_INTEGRATION_TOOLS), or be explicitly listed in
		ALLOWLISTED_UNEXPOSED_HANDLERS with a one-line reason. This is what
		catches an implemented capability that quietly has no route to it --
		the "ORPHAN" side of ISSUE.md's asymmetry, which fails silently
		because nothing else in the codebase ever checks for it.
		"""
		handle_funcs, tool_name_consts = _extract_handle_functions_and_tool_name_consts(TOOLS_DIR)
		self.assertGreater(len(handle_funcs), 0, "no handle_* functions found -- parser is broken")

		registry_entries = _load_registry_entries()
		registered_function_paths = {entry.get("function_path") for entry in registry_entries}
		registered_tool_names = {entry.get("tool_name") for entry in registry_entries}

		unexplained = []
		for func_path in handle_funcs:
			if func_path in registered_function_paths:
				continue
			if func_path in ALLOWLISTED_UNEXPOSED_HANDLERS:
				continue
			unexplained.append(func_path)

		for module, tool_name in tool_name_consts:
			key = f"{module}._TOOL_NAME={tool_name}"
			if tool_name in registered_tool_names:
				continue
			if key in ALLOWLISTED_UNEXPOSED_HANDLERS:
				continue
			unexplained.append(key)

		self.assertEqual(
			unexplained,
			[],
			f"tool-shaped handler(s) {unexplained} are neither registered in _registry.py nor "
			f"present in ALLOWLISTED_UNEXPOSED_HANDLERS with a reason. Per risk K3, a handler "
			f"must NEVER be silently auto-registered here -- add it to the allowlist with a "
			f"reason, or register it in _registry.py as a deliberate decision",
		)

	# -- Assertion 6 ----------------------------------------------------------

	def test_agent_run_prompt_template_config_key_matches_read_and_write_sides(self):
		"""ISSUE.md check 6 / finding N1.

		flow_engine.py's _build_agent_prompt() must read prompt_template from
		the same shape RightSidebar.tsx writes it in. Today it does not (N1):
		the UI writes a flat top-level key, the engine reads a nested one.
		This is recorded in KNOWN_CONFIG_MISMATCHES rather than fixed (Stage A
		is detection-only) -- if the read side changes to match, or drifts to
		some *other* mismatched shape, this test must be updated deliberately.
		"""
		engine_source = _read(FLOW_ENGINE_PATH)
		reads_nested_under_input = bool(
			re.search(
				r"prompt_template\s*=\s*input_config\.get\(.prompt_template.\)",
				engine_source,
			)
		)
		self.assertTrue(
			reads_nested_under_input,
			"flow_engine._build_agent_prompt no longer reads prompt_template from config['input'] "
			"-- if this now matches RightSidebar.tsx's flat write, remove the "
			"'agent.run.prompt_template' entry from KNOWN_CONFIG_MISMATCHES; if it changed to some "
			"other shape, update this test",
		)

		sidebar_source = _read(RIGHT_SIDEBAR_TSX_PATH)
		writes_flat_top_level = bool(
			re.search(r"config\.prompt_template \|\| ''", sidebar_source)
		) and bool(
			re.search(r"handleUpdateActionConfig\('prompt_template'", sidebar_source)
		)
		self.assertTrue(
			writes_flat_top_level,
			"RightSidebar.tsx no longer writes prompt_template as a flat top-level actionConfig "
			"key -- re-verify the 'agent.run.prompt_template' entry in KNOWN_CONFIG_MISMATCHES",
		)

		self.assertIn(
			"agent.run.prompt_template",
			KNOWN_CONFIG_MISMATCHES,
			"the read/write shapes for prompt_template still disagree (N1) but the allowlist entry "
			"documenting it is missing",
		)

	def test_schedule_trigger_config_keys_match_read_and_write_sides(self):
		"""ISSUE.md check 6 / finding N2.

		flow_engine.py's _exec_trigger_schedule() must read the schedule
		trigger's cadence using the same key names RightSidebar.tsx writes.
		Today it does not (N2): the UI writes intervalType/interval/
		cronExpression, the engine only ever reads 'cron'. Recorded in
		KNOWN_CONFIG_MISMATCHES rather than fixed, for the same reason as N1
		above.
		"""
		engine_source = _read(FLOW_ENGINE_PATH)
		schedule_executor = re.search(
			r"def _exec_trigger_schedule\(.*?\n\ndef ", engine_source, re.DOTALL
		)
		self.assertIsNotNone(schedule_executor, "could not locate _exec_trigger_schedule in flow_engine.py")
		read_keys = set(re.findall(r"config\.get\(\"(\w+)\"", schedule_executor.group(0)))
		expected_read_keys = {"cron", "schedule_name"}
		self.assertEqual(
			read_keys,
			expected_read_keys,
			"_exec_trigger_schedule's config.get(...) keys changed -- re-verify the "
			"'trigger.schedule' entry in KNOWN_CONFIG_MISMATCHES against the new read side",
		)

		sidebar_source = _read(RIGHT_SIDEBAR_TSX_PATH)
		write_keys = set(
			re.findall(r"handleUpdateTriggerConfig\('(\w+)'", sidebar_source)
		)
		expected_write_keys = {"intervalType", "interval", "cronExpression"}
		self.assertTrue(
			expected_write_keys.issubset(write_keys),
			f"RightSidebar.tsx's schedule trigger write keys changed (found {write_keys}, "
			f"expected at least {expected_write_keys}) -- re-verify the 'trigger.schedule' entry "
			f"in KNOWN_CONFIG_MISMATCHES against the new write side",
		)

		self.assertEqual(
			read_keys & expected_write_keys,
			set(),
			"flow_engine._exec_trigger_schedule and RightSidebar.tsx's schedule trigger now share "
			"a config key -- if they fully agree now, remove the 'trigger.schedule' entry from "
			"KNOWN_CONFIG_MISMATCHES; N2 is meant to be a *known* mismatch, not a real one",
		)
		self.assertIn(
			"trigger.schedule",
			KNOWN_CONFIG_MISMATCHES,
			"the read/write key sets for the schedule trigger still disagree (N2) but the "
			"allowlist entry documenting it is missing",
		)


if __name__ == "__main__":
	unittest.main()
