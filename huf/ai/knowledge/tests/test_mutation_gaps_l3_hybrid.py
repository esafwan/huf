"""Mutation-audit gap tests for lane L3-HYBRID (fts_query + weighted RRF), Track-Item: AUDIT-MUT-2."""

import unittest

from huf.ai.knowledge.backends.fts_query import build_fts_query
from huf.ai.knowledge.tests.test_hybrid_fts_query import TestHybridSearchRuntime


class TestBuildFtsQueryBoundaries(unittest.TestCase):
	def test_repeated_terms_are_deduped_case_insensitively(self):
		self.assertEqual(build_fts_query("Rewards rewards REWARDS shop"), '"Rewards" OR "shop"')

	def test_cap_is_exactly_32_distinct_terms(self):
		# Literal 32 on purpose: the existing test compares against the constant it is checking.
		words = [f"w{i}" for i in range(40)]
		self.assertEqual(build_fts_query(" ".join(words)).count(" OR ") + 1, 32)
		self.assertEqual(build_fts_query(" ".join(words[:32])).count(" OR ") + 1, 32)
		self.assertEqual(build_fts_query(" ".join(words[:31])).count(" OR ") + 1, 31)

	def test_duplicates_do_not_eat_the_cap(self):
		words = [w for i in range(32) for w in (f"w{i}", f"W{i}")]
		self.assertEqual(build_fts_query(" ".join(words)).count(" OR ") + 1, 32)


class TestRrfScoreValues(unittest.TestCase):
	"""The fused score itself must carry the 2:1 weights (the constant alone is not enough)."""

	setUp = TestHybridSearchRuntime.setUp
	tearDown = TestHybridSearchRuntime.tearDown

	def test_vector_and_keyword_hit_scores_weighted_sum(self):
		res = self.b.search("points", top_k=4)
		# 'points' embeds to the rewards vector (vector rank 1) and keyword-matches only that chunk (rank 1).
		self.assertEqual(res[0].chunk_id, "rewards")
		self.assertAlmostEqual(res[0].score, 2.0 / 61 + 1.0 / 61, places=9)

	def test_vector_only_hit_gets_vector_weight_alone(self):
		res = self.b.search("points", top_k=4)
		self.assertAlmostEqual(res[1].score, 2.0 / 62, places=9)
