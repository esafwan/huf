"""Standalone unit tests for HTMLExtractor.extract_from_content.

These tests must run without a Frappe runtime. The ``huf`` package's
``__init__.py`` imports frappe eagerly, so the extractors package and
html.py are loaded here directly by file path instead of through
``huf.ai.knowledge...``. html.py itself imports frappe only inside
``TextExtractor.get_extractor`` (never at module level) — this loading
strategy keeps it that way.
"""

import importlib.util
import os
import pathlib
import sys
import tempfile

_TEST_DIR = pathlib.Path(__file__).resolve().parent
_EXTRACTORS_DIR = _TEST_DIR.parent / "extractors"

# Private top-level module names so we never shadow a real installed
# package (e.g. something named "extractors") in sys.modules.
_PACKAGE_NAME = "_huf_knowledge_extractors"


def _load_extractors_package():
	"""Load huf/ai/knowledge/extractors/__init__.py as a standalone package."""
	if _PACKAGE_NAME in sys.modules:
		return sys.modules[_PACKAGE_NAME]

	spec = importlib.util.spec_from_file_location(
		_PACKAGE_NAME,
		_EXTRACTORS_DIR / "__init__.py",
		submodule_search_locations=[str(_EXTRACTORS_DIR)],
	)
	package = importlib.util.module_from_spec(spec)
	sys.modules[_PACKAGE_NAME] = package
	spec.loader.exec_module(package)
	return package


def _load_html_extractor_module():
	"""Load huf/ai/knowledge/extractors/html.py into that package."""
	package = _load_extractors_package()
	spec = importlib.util.spec_from_file_location(
		f"{_PACKAGE_NAME}.html", _EXTRACTORS_DIR / "html.py"
	)
	module = importlib.util.module_from_spec(spec)
	sys.modules[spec.name] = module
	spec.loader.exec_module(module)
	return module


HTMLExtractor = _load_html_extractor_module().HTMLExtractor

INLINE_HTML = """<html>
<head>
	<title>Knowledge Audit</title>
	<style>body { color: red; }</style>
</head>
<body>
	<script>var ignoreMe = "nope";</script>
	<h1>Hello</h1>
	<p>World of knowledge.</p>
</body>
</html>"""


def test_extract_from_content_extracts_text_and_title():
	result = HTMLExtractor().extract_from_content(INLINE_HTML)

	assert result.text == "Hello World of knowledge."
	assert result.title == "Knowledge Audit"
	assert result.metadata == {"file_type": "html"}
	assert result.character_count == len(result.text)


def test_extract_from_content_skips_script_and_style():
	result = HTMLExtractor().extract_from_content(INLINE_HTML)

	assert "ignoreMe" not in result.text
	assert "color: red" not in result.text


def test_extract_from_content_handles_empty_content():
	result = HTMLExtractor().extract_from_content("")

	assert result.text == ""
	assert result.metadata == {"file_type": "html"}


def test_extract_from_content_falls_back_to_url_domain_for_title():
	result = HTMLExtractor().extract_from_content(
		"<html><body><p>Fallback title test</p></body></html>",
		source_url="https://docs.example.com/page",
	)

	assert result.text == "Fallback title test"
	assert result.title == "docs.example.com"


def test_extract_from_file_path_behavior_unchanged():
	extractor = HTMLExtractor()

	with tempfile.NamedTemporaryFile(
		"w", suffix=".html", delete=False, encoding="utf-8"
	) as f:
		f.write(INLINE_HTML)
		file_path = f.name

	try:
		result = extractor.extract(file_path)
	finally:
		os.unlink(file_path)

	# Same text and title shape as extract_from_content; the inline HTML
	# has a <title>, so it wins over the file-name fallback.
	assert result.text == "Hello World of knowledge."
	assert result.title == "Knowledge Audit"
	assert result.metadata == {"file_type": "html"}

	with tempfile.NamedTemporaryFile(
		"w", suffix=".html", delete=False, encoding="utf-8"
	) as f:
		f.write("<html><body><p>No title here</p></body></html>")
		no_title_path = f.name

	try:
		no_title_result = extractor.extract(no_title_path)
	finally:
		os.unlink(no_title_path)

	assert no_title_result.title == os.path.basename(no_title_path)
	assert no_title_result.text == "No title here"
