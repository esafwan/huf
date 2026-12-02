"""Bench-less tests for cross-source score normalisation."""

import unittest

from huf.ai.knowledge.ranking.score_merge import merge_rank


def rows(source, scores):
	return [{"source": source, "score": s, "chunk_id": f"{source}{i}"} for i, s in enumerate(scores)]


class TestMergeRank(unittest.TestCase):
	def test_three_sources_mismatched_scales_all_contribute(self):
		bm25, cos, rrf = rows("bm25", [3.2, 2.9, 2.5]), rows("cos", [0.43, 0.4]), rows("rrf", [0.033, 0.03])
		top = merge_rank(bm25 + cos + rrf, ["bm25", "cos", "rrf"])[:3]
		self.assertEqual({r["source"] for r in top}, {"bm25", "cos", "rrf"})

	def test_raw_scores_untouched(self):
		out = merge_rank(rows("a", [3.0]) + rows("b", [0.03]), ["a", "b"])
		self.assertEqual(sorted(r["score"] for r in out), [0.03, 3.0])

	def test_single_source_sorted_by_raw_score(self):
		out = merge_rank(rows("a", [0.1, 0.9, 0.5]), ["a"])
		self.assertEqual([r["score"] for r in out], [0.9, 0.5, 0.1])

	def test_ties_follow_source_order(self):
		out = merge_rank(rows("b", [1.0]) + rows("a", [1.0]), ["a", "b"])
		self.assertEqual([r["source"] for r in out], ["a", "b"])

	def test_empty(self):
		self.assertEqual(merge_rank([], ["a"]), [])

	def test_empty_source_ignored(self):
		out = merge_rank(rows("a", [0.2, 0.9]), ["a", "b"])
		self.assertEqual([r["score"] for r in out], [0.9, 0.2])

	def test_within_source_order_preserved(self):
		out = merge_rank(rows("a", [3, 2, 1]) + rows("b", [0.3, 0.2]), ["a", "b"])
		self.assertEqual([r["chunk_id"] for r in out if r["source"] == "a"], ["a0", "a1", "a2"])


def chunk(source, score, title, text, i=0):
	return {"source": source, "score": score, "chunk_id": f"{source}{i}", "title": title, "text": text}


class TestMergeDedupAndTies(unittest.TestCase):
	def test_same_passage_from_two_sources_fills_one_slot(self):
		a = [chunk("a", 0.9, "Doc", "Same passage text.")]
		b = [chunk("b", 0.8, "Doc", "same  passage TEXT"), chunk("b", 0.5, "Other", "different", 1)]
		out = merge_rank(a + b, ["a", "b"])
		self.assertEqual(len(out), 2)
		self.assertEqual(out[0]["source"], "a")
		self.assertEqual(out[0]["also_in"], ["b"])

	def test_rank1_tie_goes_to_the_stronger_normalised_score(self):
		weak = [chunk("weak", 0.02, "W", "w text")]  # RRF scale: tiny
		strong = [chunk("strong", 0.91, "S", "s text")]  # cosine: very close
		out = merge_rank(weak + strong, ["weak", "strong"])
		self.assertEqual(out[0]["source"], "strong")

	def test_tie_break_respects_explicit_score_kinds(self):
		a = [chunk("a", 0.033, "A", "a text")]  # near-perfect RRF
		b = [chunk("b", 0.2, "B", "b text")]  # poor cosine
		out = merge_rank(a + b, ["b", "a"], score_kinds={"a": "rank_fusion", "b": "cosine"})
		self.assertEqual(out[0]["source"], "a")


class TestQualityAndKinds(unittest.TestCase):
	"""Pin the tie-break scale (mutation audit mut-frontend-a)."""

	def test_explicit_kinds(self):
		from huf.ai.knowledge.ranking.score_merge import RRF_MAX, quality

		self.assertAlmostEqual(quality(RRF_MAX / 2, "rank_fusion"), 0.5)
		self.assertEqual(quality(0.5, "rank_fusion"), 1.0)  # capped
		self.assertAlmostEqual(quality(5.0, "bm25"), 0.5)
		self.assertAlmostEqual(quality(15.0, "bm25"), 0.75)
		self.assertEqual(quality(5.0, "cosine"), 1.0)  # capped
		self.assertEqual(quality(-3, "cosine"), 0.0)  # negatives clamp to zero
		self.assertEqual(quality(-3, "bm25"), 0.0)

	def test_kind_guessed_from_magnitude(self):
		from huf.ai.knowledge.ranking.score_merge import RRF_MAX, quality

		self.assertAlmostEqual(quality(8.0), 8.0 / 13.0)  # bm25
		self.assertEqual(quality(1.0), 1.0)  # 1.0 is cosine, not bm25 (1/6)
		self.assertAlmostEqual(quality(0.03), 0.03 / RRF_MAX)  # rank fusion
		self.assertEqual(quality(0.05), 0.05)  # 0.05 is cosine, not rank fusion (capped 1.0)
		self.assertEqual(quality(0.5), 0.5)

	def _tied(self, **kw):
		a = {"source": "A", "score": 0.5, "chunk_id": "a", "text": "ta", "title": "a"}
		b = {"source": "B", "score": 0.5, "chunk_id": "b", "text": "tb", "title": "b"}
		return merge_rank([a, b], ["B", "A"], **kw)

	def test_equal_scores_without_kinds_fall_back_to_source_order(self):
		self.assertEqual([r["source"] for r in self._tied()], ["B", "A"])

	def test_score_kinds_mapping_breaks_rank_ties_by_quality(self):
		out = self._tied(score_kinds={"A": "cosine", "B": "bm25"})  # 0.5 cosine beats 0.5 bm25 (0.09)
		self.assertEqual([r["source"] for r in out], ["A", "B"])

	def test_row_score_kind_is_used_without_a_mapping(self):
		a = {"source": "A", "score": 0.5, "score_kind": "cosine", "text": "ta", "title": "a"}
		b = {"source": "B", "score": 0.5, "score_kind": "bm25", "text": "tb", "title": "b"}
		self.assertEqual([r["source"] for r in merge_rank([a, b], ["B", "A"])], ["A", "B"])

	def test_mapping_wins_over_row_kind(self):
		a = {"source": "A", "score": 0.5, "score_kind": "bm25", "text": "ta", "title": "a"}
		b = {"source": "B", "score": 0.5, "score_kind": "bm25", "text": "tb", "title": "b"}
		out = merge_rank([a, b], ["B", "A"], score_kinds={"A": "cosine"})
		self.assertEqual([r["source"] for r in out], ["A", "B"])
