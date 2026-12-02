"""Bench-less tests for the hybrid FTS query builder and fusion weights (B1)."""

import sqlite3
import unittest

from huf.ai.knowledge.backends.fts_query import (
	KEYWORD_RRF_WEIGHT,
	MAX_FTS_TERMS,
	VECTOR_RRF_WEIGHT,
	build_fts_query,
)


def _match(expr: str) -> list:
	"""Run ``expr`` through a real FTS5 MATCH; raises sqlite3.OperationalError if invalid."""
	c = sqlite3.connect(":memory:")
	c.execute("create virtual table t using fts5(a, tokenize='porter unicode61')")
	for text in ("refund policy for returned items", "café menu", "AND OR NOT near star"):
		c.execute("insert into t values (?)", (text,))
	return c.execute("select a from t where t match ?", (expr,)).fetchall()


class TestBuildFtsQuery(unittest.TestCase):
	def test_paraphrase_drops_stopwords(self):
		q = build_fts_query("Do I earn rewards when I shop and what can I trade them for?")
		self.assertEqual(q, '"earn" OR "rewards" OR "shop" OR "trade"')

	def test_single_content_word_is_quoted(self):
		self.assertEqual(build_fts_query("What is the refund?"), '"refund"')

	def test_all_stopwords_falls_back_to_original_tokens(self):
		self.assertEqual(build_fts_query("what is this"), '"what" OR "is" OR "this"')

	def test_punctuation_only_matches_nothing_but_is_valid(self):
		for q in ("?!", "...", "---", '"', "()", "*", "::"):
			expr = build_fts_query(q)
			self.assertEqual(_match(expr), [], q)

	def test_empty_and_whitespace(self):
		for q in ("", "   ", "\n\t", None):
			self.assertEqual(_match(build_fts_query(q)), [])

	def test_operators_are_literal_not_syntax(self):
		for q in ("AND", "OR", "NOT", "NEAR", "refund AND OR NOT", "NEAR(a b)", "a*", "^start", "col:term", "-minus", "a OR"):
			_match(build_fts_query(q))  # must not raise

	def test_quotes_and_parentheses(self):
		expr = build_fts_query('"refund policy" (returned) \'items\'')
		self.assertEqual(expr, '"refund" OR "policy" OR "returned" OR "items"')
		self.assertTrue(_match(expr))

	def test_unicode_kept(self):
		expr = build_fts_query("¿café menu?")
		self.assertEqual(expr, '"café" OR "menu"')
		self.assertTrue(_match(expr))

	def test_very_long_query_is_capped(self):
		expr = build_fts_query(" ".join(f"word{i}" for i in range(5000)))
		self.assertEqual(expr.count(" OR ") + 1, MAX_FTS_TERMS)
		_match(expr)

	def test_duplicates_collapsed(self):
		self.assertEqual(build_fts_query("refund refund Refund"), '"refund"')

	def test_weights_vector_above_keyword_default_2_to_1(self):
		self.assertEqual((VECTOR_RRF_WEIGHT, KEYWORD_RRF_WEIGHT), (2.0, 1.0))


if __name__ == "__main__":
	unittest.main()
