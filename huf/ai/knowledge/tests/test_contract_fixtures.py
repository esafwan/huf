# ruff: noqa: S101
"""Golden fixtures for the Knowledge backend <-> frontend JSON contracts.

Runs the real backend functions on mocked inputs and compares the JSON they produce with
``frontend/src/test-fixtures/contracts/*.json``. The vitest contract tests load the same
files and check them against the TypeScript types and render the UI from them, so a shape
change on either side fails a test. Regenerate after an intended change with
``HUF_UPDATE_CONTRACT_FIXTURES=1``.
"""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import frappe

from huf.ai.knowledge import citations, retriever
from huf.ai.knowledge.api import embedding_models, library
from huf.ai.knowledge.backends import ChunkResult
from huf.ai.knowledge.citations import postcheck
from huf.ai.knowledge.insights import overview, playground

FIXTURES = Path(__file__).resolve().parents[4] / "frontend" / "src" / "test-fixtures" / "contracts"
UPDATE = os.environ.get("HUF_UPDATE_CONTRACT_FIXTURES") == "1"


def _normalise(value):
	"""Drop wall-clock noise so the golden files are stable."""
	if isinstance(value, dict):
		return {k: (7 if k == "latency_ms" else _normalise(v)) for k, v in value.items()}
	if isinstance(value, list):
		return [_normalise(v) for v in value]
	return value


def _check(name: str, payload) -> None:
	text = json.dumps(_normalise(payload), indent="\t", sort_keys=True, default=str) + "\n"
	path = FIXTURES / f"{name}.json"
	if UPDATE or not path.exists():
		FIXTURES.mkdir(parents=True, exist_ok=True)
		path.write_text(text)
	assert path.read_text() == text, f"{name}.json is stale: rerun with HUF_UPDATE_CONTRACT_FIXTURES=1"


def _chunk(cid, score, title, text="Refunds are issued within 14 days of the request."):
	return ChunkResult(chunk_id=cid, text=text, title=title, score=score, metadata={"input_id": "KI-1"})


class _Src:
	def __init__(self, status, ktype):
		self.status, self.knowledge_type, self.disabled = status, ktype, 0


SOURCES = {"KS-hybrid": _Src("Ready", "sqlite_hybrid"), "KS-vec": _Src("Pending", "sqlite_vec"), "KS-pine": _Src("Ready", "pinecone")}


def _backend_for(ktype):
	backend = MagicMock()
	if ktype == "pinecone":
		backend.search.side_effect = RuntimeError("Pinecone returned 401 Unauthorized")
	else:
		backend.search.return_value = [_chunk("c1", 0.031, "refunds.md"), _chunk("c2", 0.012, "shipping.md")]
	return lambda: backend


def _playground(query="refund", **kw):
	with (
		patch.object(retriever.frappe, "get_doc", side_effect=lambda _dt, n: SOURCES[n]),
		patch.object(retriever.frappe, "has_permission", return_value=True),
		patch.object(retriever.frappe, "log_error"),
		patch.object(retriever.search_health, "record_success"),
		patch.object(retriever.search_health, "record_failure"),
		patch.object(retriever, "get_backend", side_effect=_backend_for),
		patch.object(retriever, "_build_backend_config", return_value={}),
		patch.object(retriever, "_input_labels", return_value={}),
		patch.object(playground.frappe, "has_permission", return_value=True),
		patch.object(playground, "get_search_diagnostics", return_value=[{"source": "KS-vec", "status": "Pending", "reason": "Still indexing"}]),
	):
		return playground.playground_search("KS-hybrid", query, sources=json.dumps(["KS-vec", "KS-pine"]), **kw)


class TestContractFixtures(unittest.TestCase):
	def test_playground(self):
		out = _playground(top_k=5, min_score=0.02, mode="hybrid")
		self.assertTrue(out["excluded"], "fixture must cover an excluded chunk")
		self.assertTrue(out["errors"], "fixture must cover a failed source")
		_check("playground", out)

	def test_playground_empty_query_detailed(self):
		from huf.huf.doctype.knowledge_source import knowledge_source as ks

		with patch.object(ks.frappe, "has_permission", return_value=True):
			_check("playground_empty_query", ks.test_search("KS-hybrid", "  ", detailed=1))

	def test_citations_persisted(self):
		results = [
			{"text": "Refunds take 14 days.", "source": "KS-hybrid", "title": "refunds.md", "score": 0.8123, "ref": "refunds.md#1"},
			{"text": "Shipping is free over 50.", "source": "KS-hybrid", "title": "shipping.md", "score": 0.4, "ref": None},
		]
		store = {"v": None}
		db = MagicMock()
		db.get_value.side_effect = lambda *_a, **_k: store["v"]
		db.set_value.side_effect = lambda _d, _n, _f, val, **_k: store.update(v=val)
		flags = __import__("types").SimpleNamespace(huf_current_agent_run_id="RUN-contract")
		with patch.object(frappe, "db", db), patch.object(frappe, "flags", flags):
			citations._RUN_STATE.clear()
			citations.reserve_citations(results)
			postcheck.mark_run_citations("RUN-contract", "Refunds take 14 days [1].")
		persisted = json.loads(store["v"])
		self.assertEqual(persisted[0]["cited"], True)
		_check("run_citations", persisted)

	def test_overview(self):
		rows = [
			{"creation": "2026-06-01 10:00:00", "knowledge_source": "KS-hybrid", "agent": "Support", "run_id": "RUN-1", "query_hash": "h1", "query_text": "refund timing", "result_count": 0, "top_score": None, "latency_ms": 40},
			{"creation": "2026-06-01 11:00:00", "knowledge_source": "KS-vec", "agent": "Support", "run_id": "RUN-1", "query_hash": "h2", "query_text": "Refund timing?", "result_count": 2, "top_score": 0.31, "latency_ms": 80},
			{"creation": "2026-06-02 11:00:00", "knowledge_source": "KS-vec", "agent": "Sales", "run_id": "RUN-2", "query_hash": "h3", "query_text": "pricing", "result_count": 3, "top_score": 0.9, "latency_ms": 60},
		]
		sources = [
			{"name": "KS-hybrid", "source_name": "Hybrid", "status": "Ready", "disabled": 0, "error_message": None, "knowledge_type": "sqlite_hybrid"},
			{"name": "KS-vec", "source_name": "Vec", "status": "Error", "disabled": 0, "error_message": "401 Unauthorized", "knowledge_type": "sqlite_vec"},
		]
		inputs = {
			"errors": [{"knowledge_source": "KS-hybrid", "error_message": "Could not read file"}],
			"queue": [{"name": "KI-1", "title": "a.pdf", "file_name": "a.pdf", "knowledge_source": "KS-hybrid", "status": "Error", "error_message": "Could not read file"}],
			"counts": [{"status": "Error", "n": 1}, {"status": "Pending", "n": 2}],
		}
		agent_runs = [
			{"name": "RUN-1", "response": "Within 14 days [1].", "knowledge_citations": json.dumps([{"n": 1, "source": "KS-hybrid", "title": "refunds.md"}, {"n": 2, "source": "KS-vec", "title": "old.md"}])},
		]

		def get_list(doctype, **kw):
			if doctype == "Knowledge Source":
				return sources
			if doctype == "Knowledge Input":
				if kw.get("group_by"):
					return inputs["counts"]
				return inputs["queue"] if "title" in kw.get("fields", []) else inputs["errors"]
			if doctype == "Knowledge Retrieval Log":
				return rows
			if doctype == "Agent Run":
				return agent_runs
			raise AssertionError(doctype)

		with (
			patch.object(overview.frappe, "has_permission", return_value=True),
			patch.object(overview.frappe, "get_list", side_effect=get_list),
			patch.object(overview.frappe, "get_all", return_value=[{"name": "RUN-1", "cost": 0.0123}, {"name": "RUN-2", "cost": 0.004}]),
			patch.object(overview, "get_datetime", return_value=__import__("datetime").datetime(2026, 6, 1)),
			patch.object(overview, "add_days", return_value="2026-06-01"),
			patch.object(overview, "add_to_date", return_value=__import__("datetime").datetime(2026, 5, 31)),
			patch.object(overview, "getdate", side_effect=lambda v=None: __import__("datetime").date.fromisoformat(str(v)[:10]) if v else __import__("datetime").date(2026, 6, 2)),
		):
			out = overview.get_overview(days=2)
		self.assertTrue(out["missed"]["rows"], "fixture must cover a missed query")
		_check("overview", out)

	def test_library(self):
		light = [
			{"name": "KS-a", "source_name": "A", "status": "Ready", "disabled": 0, "modified": "2026-06-01 00:00:00", "error_message": None},
			{"name": "KS-b", "source_name": "B", "status": "Error", "disabled": 0, "modified": "2026-06-02 00:00:00", "error_message": "401 Unauthorized"},
			{"name": "KS-c", "source_name": "C", "status": "Ready", "disabled": 0, "modified": "2026-06-03 00:00:00", "error_message": None},
		]
		full = [
			{**s, "description": "d", "knowledge_type": "sqlite_fts", "scope": "Site", "total_chunks": 4, "creation": "2026-05-01 00:00:00"} for s in light
		]
		counts = [
			{"knowledge_source": "KS-a", "status": "Indexed", "count": 3},
			{"knowledge_source": "KS-c", "status": "Indexed", "count": 2},
			{"knowledge_source": "KS-c", "status": "Error", "count": 1},
		]

		def get_list(doctype, **kw):
			if doctype == "Knowledge Input":
				return counts if kw.get("group_by") else [{"knowledge_source": "KS-c", "error_message": "Could not read file"}]
			return full if "description" in kw["fields"] else light

		with patch.object(library.frappe, "has_permission", return_value=True), patch.object(library.frappe, "get_list", side_effect=get_list):
			_check("library", library.get_library())

	def test_embedding_options(self):
		providers = [
			{"name": "Gem", "provider_name": "Google Gemini", "provider_brand": "Google", "is_local_llm": 0, "api_base_url": None, "url": None},
			{"name": "Ant", "provider_name": "Anthropic", "provider_brand": "Anthropic", "is_local_llm": 0, "api_base_url": None, "url": None},
		]
		models = [
			{"model_name": "gemini-embedding-001", "provider": "Gem"},
			{"model_name": "claude-sonnet", "provider": "Ant"},
		]

		def get_list(doctype, **_kw):
			return providers if doctype == "AI Provider" else [dict(m) for m in models]

		with (
			patch.object(embedding_models.frappe, "has_permission", return_value=True),
			patch.object(embedding_models.frappe, "get_list", side_effect=get_list),
			patch.object(embedding_models, "get_decrypted_password", return_value="k"),
		):
			out = embedding_models.get_embedding_options()
		self.assertTrue(any(m.get("model_id") for m in out["models"]))
		_check("embedding_options", out)
