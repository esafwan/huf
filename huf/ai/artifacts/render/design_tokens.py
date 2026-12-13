# Copyright (c) 2026, Tridz Technologies Pvt Ltd and contributors
# For license information, please see license.txt

"""Document design tokens: loader and exporters.

``design_tokens.json`` (next to this file) is the single source of truth for
document typography, colour, spacing and page geometry. Everything that draws
a document reads it through this module:

- ``html.py`` builds PRINT_STYLESHEET from ``css_custom_properties()`` and the
  helpers below (the in-app Document view and the WeasyPrint PDF share it).
- ``components.py`` takes its default ``THEME`` palette from ``theme()``.
- ``docx.py`` reads fonts, sizes, spacing, borders and page geometry from
  ``tokens()`` and converts units with ``half_points`` / ``eighths`` / ``twips``.
- The frontends import a generated snapshot (``frontend/src/generated/``),
  written by ``python -m huf.ai.artifacts.render.design_tokens --write`` and
  kept current by ``test_design_tokens``.

Pure stdlib on purpose: the generator must run without a Frappe site.
"""

import json
import os
from functools import lru_cache

TOKENS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "design_tokens.json")

#: Frontend snapshot paths, relative to the huf repository root.
SNAPSHOT_TS = "frontend/src/generated/documentTokens.ts"
SNAPSHOT_CSS = "frontend/src/generated/document-tokens.css"

HEADING_LEVELS = ("h1", "h2", "h3", "h4", "h5", "h6")


@lru_cache(maxsize=1)
def _load() -> str:
	with open(TOKENS_PATH, encoding="utf-8") as handle:
		return handle.read()


def tokens() -> dict:
	"""A fresh copy of the token tree (callers may mutate it safely)."""
	return json.loads(_load())


def theme() -> dict:
	"""The default component palette: custom-property name (without ``--``)
	-> ``#RRGGBB``. Authors override these in a ``:root`` rule; the DOCX
	writer re-reads the override (see components.py)."""
	return {name: spec["hex"] for name, spec in tokens()["color"].items()}


def font_stack(role: str) -> str:
	"""CSS font-family value for ``body``, ``heading`` or ``mono``."""
	families = tokens()["font"][role]["stack"]
	generic = {"sans-serif", "serif", "monospace", "-apple-system", "BlinkMacSystemFont", "ui-monospace"}
	return ", ".join(f if f in generic else f"'{f}'" for f in families)


def docx_font(role: str) -> str:
	return tokens()["font"][role]["docx"]


def google_font_specs() -> list[str]:
	"""Google Fonts specs for the token families (deduplicated, in order)."""
	specs = []
	for spec in tokens()["font"].values():
		if spec.get("google_spec") and spec["google_spec"] not in specs:
			specs.append(spec["google_spec"])
	return specs


# -- unit conversions (DOCX) ------------------------------------------------


def half_points(pt: float) -> int:
	"""w:sz is in half-points; token sizes are whole or half points."""
	return int(round(pt * 2))


def eighths(pt: float) -> int:
	"""Border widths (w:sz on a border) are in eighths of a point."""
	return int(round(pt * 8))


def twips(pt: float) -> int:
	"""Indents, spacing and cell margins are in twentieths of a point."""
	return int(round(pt * 20))


def _num(value: float) -> str:
	return f"{value:g}"


# -- CSS ---------------------------------------------------------------------


def css_custom_properties(include_colors: bool = True) -> str:
	"""Every token as a CSS custom property inside one ``:root`` block.

	Colour tokens keep their historical short names (``--ink``, ``--accent``,
	...) because authors re-theme documents through exactly those; the rest
	are namespaced ``--doc-*``. ``include_colors=False`` omits the colours
	for the document stylesheet, where components.theme_css() declares them."""
	t = tokens()
	lines = [f"\t--{name}: {spec['hex']};" for name, spec in t["color"].items()] if include_colors else []
	for role in t["font"]:
		lines.append(f"\t--doc-font-{role}: {font_stack(role)};")
	for step, spec in t["type"].items():
		lines.append(f"\t--doc-size-{step}: {_num(spec['pt'])}pt;")
		if "line_height" in spec:
			lines.append(f"\t--doc-leading-{step}: {_num(spec['line_height'])};")
		if "weight" in spec:
			lines.append(f"\t--doc-weight-{step}: {spec['weight']};")
		if spec.get("tracking_em"):
			lines.append(f"\t--doc-tracking-{step}: {_num(spec['tracking_em'])}em;")
		for key in ("space_before_pt", "space_after_pt"):
			if key in spec:
				lines.append(f"\t--doc-{key.replace('_pt', '').replace('_', '-')}-{step}: {_num(spec[key])}pt;")
	for key, value in t["space"].items():
		lines.append(f"\t--doc-{key.replace('_pt', '').replace('_', '-')}: {_num(value)}pt;")
	for key, value in t["border"].items():
		lines.append(f"\t--doc-border-{key.replace('_pt', '').replace('_', '-')}: {_num(value)}pt;")
	page = t["page"]
	lines.append(f"\t--doc-page-margin: {_num(page['margin_cm'])}cm;")
	return ":root {\n" + "\n".join(lines) + "\n}\n"


# -- frontend snapshot -------------------------------------------------------

_GENERATED_HEADER = (
	"GENERATED FILE - do not edit. Source: huf/ai/artifacts/render/design_tokens.json.\n"
	"Regenerate: python -m huf.ai.artifacts.render.design_tokens --write (from the huf repo root)."
)


def snapshot_ts() -> str:
	body = json.dumps(tokens(), indent=2, ensure_ascii=False)
	return (
		f"// {_GENERATED_HEADER.replace(chr(10), chr(10) + '// ')}\n\n"
		f"export const documentTokens = {body} as const;\n\n"
		"export type DocumentTokens = typeof documentTokens;\n"
	)


def snapshot_css() -> str:
	return f"/* {_GENERATED_HEADER} */\n" + css_custom_properties().replace(":root", ".huf-document-tokens", 1)


def _repo_root() -> str:
	# huf/ai/artifacts/render -> repository root (four levels up from here)
	return os.path.abspath(os.path.join(os.path.dirname(TOKENS_PATH), "..", "..", "..", ".."))


def write_snapshots(root: str | None = None) -> list[str]:
	root = root or _repo_root()
	written = []
	for rel, content in ((SNAPSHOT_TS, snapshot_ts()), (SNAPSHOT_CSS, snapshot_css())):
		path = os.path.join(root, rel)
		os.makedirs(os.path.dirname(path), exist_ok=True)
		with open(path, "w", encoding="utf-8") as handle:
			handle.write(content)
		written.append(path)
	return written


if __name__ == "__main__":
	import sys

	if "--write" in sys.argv:
		for path in write_snapshots():
			print(path)
	else:
		sys.stdout.write(css_custom_properties())
