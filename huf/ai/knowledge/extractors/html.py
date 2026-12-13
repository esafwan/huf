"""HTML text extractor."""

import os
from html.parser import HTMLParser
from typing import Optional
from urllib.parse import urlparse

from . import TextExtractor, ExtractedText


class _HTMLTextExtractorParser(HTMLParser):
	def __init__(self):
		super().__init__()
		self.text_parts = []
		self.title = None
		self._in_script_or_style = False
		self._in_title = False

	def handle_starttag(self, tag, attrs):
		tag_lower = tag.lower()
		if tag_lower in ("script", "style"):
			self._in_script_or_style = True
		elif tag_lower == "title":
			self._in_title = True

	def handle_endtag(self, tag):
		tag_lower = tag.lower()
		if tag_lower in ("script", "style"):
			self._in_script_or_style = False
		elif tag_lower == "title":
			self._in_title = False

	def handle_data(self, data):
		if self._in_title and not self.title:
			self.title = data.strip()
		elif not self._in_script_or_style:
			if data.strip():
				self.text_parts.append(data)


class HTMLExtractor(TextExtractor):
	"""Extractor for HTML files."""

	def _parse_html(self, html_content: str) -> tuple[str, Optional[str]]:
		"""Parse HTML content into (text, title)."""
		parser = _HTMLTextExtractorParser()
		try:
			parser.feed(html_content)
		except Exception:
			pass

		text = " ".join(parser.text_parts)
		text = " ".join(text.split())

		return text, parser.title

	def extract(self, file_path: str) -> ExtractedText:
		"""Extract text from HTML file."""
		with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
			html_content = f.read()

		text, title = self._parse_html(html_content)

		return ExtractedText(
			text=text,
			title=title or os.path.basename(file_path),
			metadata={"file_type": "html"},
		)

	def extract_from_content(self, content: str, source_url: Optional[str] = None) -> ExtractedText:
		"""Extract text from an HTML string (e.g. content fetched from a URL).

		Accepts an optional source URL so that, when the HTML has no <title>,
		the URL's domain is used as the title (mirroring URLExtractor).
		"""
		text, title = self._parse_html(content or "")

		if not title and source_url:
			parsed = urlparse(source_url)
			title = parsed.netloc or source_url

		return ExtractedText(
			text=text,
			title=title,
			metadata={"file_type": "html"},
		)

