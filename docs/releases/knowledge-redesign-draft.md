# Knowledge redesign and fixes (release notes draft)

Draft for the next release. It covers the Knowledge fixes and improvements on the integration branch plus the extra lanes noted below. Version number and date to be set at release.

## Added

- **Cited-first Sources drawer.** Cited passages come first, the rest are under "Also retrieved". Passages cited by file name are marked, and a model-written "Sources:" list is hidden from the displayed answer.
- **Citation post-check.** Final answers are checked against the passages actually retrieved; renumbered markers are repaired where safe. When nothing relevant is found the agent is told the documents do not cover the question.
- **Embedding usage per source.** Tokens used for indexing and an estimated cost are shown on the source page.
- **Playground scores that mean something.** Each source reports its score kind, a suggested minimum (when known) and the search modes it supports. Results from several sources are de-duplicated; modes a source cannot run are disabled.
- **Overview insights.** Top missed queries are grouped by normalised query across sources, with a per-backend floor.
- **Failed searches are visible.** A failed search is reported as an error (not "no results"), the playground lists failed sources, and a source whose search fails three times in ten minutes is flagged Error.
- **Embedding size setting** (lane L14). Optional output size for models that support it (OpenAI `text-embedding-3`, Gemini embedding models).
- **pgvector search note** (lane L14). Sources too large to index show why search is an exact scan and how to get an index.
- **Pinecone host setting** (lane L15). Optional host for Pinecone Local or a private endpoint.
- **Retrieval log channel** (lane L16). Playground searches are logged as `playground` and kept out of agent usage numbers.
- **Skip link and a single main landmark** (lane L13).

## Changed

- Hybrid search on the built-in SQLite backend builds a safe full-text query and fuses vector and keyword ranks with a 2:1 vector-weighted reciprocal rank fusion.
- Deleting a Knowledge Source now removes its whole index (local files and external stores) and its inputs, ingestions and retrieval log rows. See [Knowledge administration](../features/knowledge-admin.md#delete-behaviour).
- The Advanced Config field on Knowledge Source is restricted to System Manager and Huf Manager.
- Knowledge mutations (rebuild index, test connection, apply search settings, retry failed inputs) accept POST only.
- Test connection is read-only for Weaviate, Chroma server and Pinecone, and gives up after 8 seconds.
- Embedding model ids are derived from the AI Provider brand, the same way chat does it. Anthropic is never offered for embeddings.
- Embedding and search errors are reported in plain words for every backend.
- The hybrid alpha input accepts fractions, and 0 (keyword only) is honoured on Weaviate.
- Playground and Sources drawer accessibility: slider thumbs and comboboxes are named, focus returns to the element that opened a dialog, sheet or drawer, import progress is announced, wrapped source headers, and contrast fixes.
- The zvec score kind follows its configured metric (lane L16).

## Fixed

- **Always-include sources were never searched.** Every Mandatory source raised an error that was reported as "Search failed" and skipped. They are searched again, with the running user's permissions.
- Deleting a source that was blocked by a link check no longer leaves it without an index.
- Single-document delete opens the backend with the source's own settings, so it works on external stores.
- Streamed tool rounds keep their trailing token usage; the cost source is reported honestly; live run stats are available.
- Anthropic streaming with tools no longer fails on the second round (streamed thinking blocks are merged before replay).
- A bad `top_k` passed to `knowledge_search` returns a clear error instead of a type error.
- Gemini embedding models no longer resolve to the wrong provider route.
- FAISS statistics count inputs correctly.
- `Agent.has_permission` accepts the `debug` and `user` arguments Frappe passes.

## Security

- Secrets in a source's Advanced Config are masked in API responses (`********`), and saving the placeholder keeps the stored value.
- Testing a connection needs permission to create (or write to) a Knowledge Source. Raw errors, hosts and keys are not returned.
- Private and internal hosts are refused for search database connections unless an administrator adds them to `huf_knowledge_allowed_hosts` in the site config.
- Search text is cut at 2000 characters, `top_k` is limited to 50, and oversized JSON arguments are rejected.

## Upgrade notes

Run `bench migrate`. Changes to the database since the previous release branch (`pre-develop`):

| DocType | Change |
|---|---|
| Knowledge Source | New read-only fields `embedding_tokens` and `embedding_cost`. |
| Knowledge Source | Advanced Config moves to permission level 1, with read and write for System Manager and Huf Manager. |
| Knowledge Source | Lane L14: new `embedding_dimensions` (Embedding Size) and read-only `search_note`. |
| Knowledge Retrieval Log | Lane L16: new `channel` Select (`agent`, `playground`; default `agent`, indexed). Existing rows read as `agent`. |
| Hooks | `ignore_links_on_delete` now lists Knowledge Input, Knowledge Ingestion and Knowledge Retrieval Log, so they do not block deleting a source (Huf removes them itself). The old `on_trash` document event for Knowledge Source was replaced by the controller's `on_trash` (snapshot) and `after_delete` (cleanup). |

The Knowledge Retrieval Log DocType, the Agent Run fields `knowledge_citations` and `knowledge_sources_skipped`, the Agent Knowledge fields `enabled`, `min_score` and `search_mode`, and the Knowledge Input field `resync_frequency` already exist on `pre-develop`; they are not new in this draft. If you upgrade from a release that predates them, `bench migrate` adds them.

Optional: set `huf_knowledge_allowed_hosts` if your search database is on a private address:

```bash
bench --site <site> set-config -p huf_knowledge_allowed_hosts '["10.0.0.5"]'
```

After changing an embedding model on an existing source, use **Rebuild Index**.

## Known limitations

- On the built-in hybrid backend (SQLite Hybrid), paraphrased questions rank lower than with a pure vector backend. In our 12-question paraphrase test the right document was first for 4 of 12 questions on hybrid and 11 of 12 on FAISS, Chroma and SQLite Vec (all 12 within the top 5).
- Scores differ by backend (see [score meanings](../features/knowledge-admin.md#score-meanings-and-suggested-minimums)). A min score that suits one source does not suit another. Hybrid and keyword scores have no useful threshold.
- Suggested minimums come from one small corpus and one embedding model; treat them as starting points.
- Search mode control only exists for backends that can run more than one mode in the app; others say "Not available for this backend".
- External backends: Test connection was verified live against Pinecone with a real key; the Pinecone host setting is covered by unit tests only and was not run against Pinecone Local; pgvector, Weaviate and Redis were not re-verified live for these lanes. Deleting a source leaves the external index, table or collection itself in place (only this source's data is removed, except Chroma server and Redis which drop this source's collection and index).
- Zip files cannot be previewed before indexing.
- Lanes L13 to L16 were built as separate branches; confirm each is merged before release.

## Rollback

Rolling the code back and running `bench migrate` on a site that was upgraded was tested. Migrate finished, and printed "Orphaned DocType(s) found: Knowledge Retrieval Log" while removing orphan DocTypes. The tables and the added columns remained in the database, existing sources, inputs, agent knowledge rows and runs were intact, and agent knowledge search kept working on the old code. The extra columns are harmless if left in place. Back up the site before any rollback.
