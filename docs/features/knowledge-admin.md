# Knowledge administration

For administrators: embedding model rules, what delete removes, security settings, external search databases, the retrieval log and how to read scores. For the user-facing flow see [Knowledge](knowledge.md).

## Embedding models

Smart search needs an embedding model from an AI provider that is set up (an API key, or a base URL for a local model). The model list in the create dialog only offers those providers.

| Provider | Rule |
|---|---|
| Gemini / Google | The model id needs the `gemini/` route, for example `gemini/gemini-embedding-001`. A bare name such as `gemini-embedding-001` makes the model library guess a different route that needs other credentials. Huf adds the route from the AI Provider for you. |
| OpenAI and most others | Huf derives the route from the AI Provider brand, the same way chat does. An id that already has a route prefix is kept. |
| OpenRouter | Prefixed with `openrouter/` when it is not already. |
| Voyage, Jina, Together, Azure | Routed by the brand (`voyage/`, `jina_ai/`, `together_ai/`, `azure/`). |
| Ollama | Uses the plain `ollama/` route for embeddings. |
| Anthropic | Has no embedding models. It is never offered, and a source pointed at an Anthropic provider fails with "Anthropic has no embedding models. Pick an embedding model from another AI provider." |

**Embedding size** (optional). Models that allow it (OpenAI `text-embedding-3` and Gemini embedding models) can return a smaller vector. Leave the field empty for the model default. Setting it on any other model is rejected with a plain message, and Vector Dimension follows the value you set. A smaller size gives a smaller, faster index.

Changing the embedding model or provider on a source that already has chunks shows a warning: the old chunks were embedded with a different model and return wrong results until you use **Rebuild Index**.

Embedding failures (wrong key, unknown model, provider down) are reported in plain words for every backend; raw provider errors are not shown.

## Delete behaviour

Deleting a Knowledge Source removes, once the delete is certain (the checks that can block a delete run first, so a blocked delete never leaves a half-removed source):

- Its **Knowledge Inputs**, **Knowledge Ingestions** and **Knowledge Retrieval Log** rows.
- The exported SQLite file attached to the source, if any.
- The index, asked of the backend itself, and then a safety sweep of local files in the site's private `knowledge` folder (`.sqlite3` with its `-wal` and `-shm` files, `_faiss`, `_chroma` and `.zvec`).

What happens in external stores:

| Store | What is removed |
|---|---|
| Chroma server | The source's collection. |
| Redis | The source's search index and its documents. |
| pgvector | Only this source's rows (matched by site and source). The table and database stay. |
| Pinecone | Only this source's namespace contents. The Pinecone index stays. |
| Weaviate | Only this source's objects (matched by site and source). The collection stays. |

If the external store cannot be reached during delete, the source is still deleted, the failure is recorded in the Error Log ("Knowledge Source teardown ... failed"), and the data in the external store may need to be removed by hand. Renaming a source moves its local index files so they are not orphaned.

## Security

- **Secrets in Advanced Config.** Values whose key looks like a secret (api key, password, secret, token, credential, private key, auth) and passwords inside connection URLs are returned as `********`. Saving the placeholder keeps the stored secret; saving any other value replaces it. Values are stored in plain text in the database (backends read them), so prefer environment variables such as `PINECONE_API_KEY` on shared systems.
- **Who can edit connection settings.** The Advanced Config field is permission level 1: only System Manager and Huf Manager can read or write it.
- **Who can test a connection.** Testing from the create dialog needs permission to create Knowledge Sources. Testing a saved source needs write permission on it, because it uses the stored embedding key. Both are POST-only. Failures are summarised in plain words; hosts, connection strings and keys are never echoed. A test gives up after 8 seconds.
- **Test connection is read-only.** For Weaviate, Chroma server and Pinecone it only lists or checks health; it does not create a collection, class or index on your server.
- **Host allowlist.** A search database address that is private (localhost, internal network ranges) is refused by default, to stop a form being used to probe your network. An administrator can trust specific hosts with the site config key `huf_knowledge_allowed_hosts`:

  ```bash
  bench --site <site> set-config -p huf_knowledge_allowed_hosts '["127.0.0.1"]'
  ```

  The value is a JSON list of host names or IPs (a comma or space separated string also works). Only System Managers see this exact command in the "That host is not allowed" message; everyone else is told to ask an administrator. Backends that store files locally (SQLite, FAISS, zvec, Chroma in File mode) have nothing to connect to and are not checked, and path-like advanced keys are ignored by the test.
- **Input caps.** Search text is cut to 2000 characters; `top_k` is limited to 50 (out-of-range values are clamped, non-numbers are rejected); JSON arguments over 20,000 characters, or filters with more than 50 keys, are rejected. Bad input gives a clean validation error, not a server error.
- **Mutations are POST-only** (rebuild index, test connection, apply search settings, retry failed inputs).

## External search databases

Requirements and notes for each backend (select **External database** in the create dialog):

| Backend | Needs | Notes |
|---|---|---|
| Chroma | Server mode: a reachable Chroma server (host, port, SSL). File mode needs nothing. | Server mode is checked against the host allowlist. |
| pgvector | A PostgreSQL server with the `vector` extension (connection mode External PostgreSQL, or Site PostgreSQL). | Up to 2000 dimensions uses a standard HNSW index. 2001 to 4000 dimensions uses a half precision (`halfvec`) HNSW index. Above 4000 no index can be built and search is an exact scan (see below). A table created earlier as `vector` keeps that type. |
| Redis | A server with the RediSearch module (for example Redis Stack; Huf talks to it through RediSearch), reachable over host and port, with optional username and password. | Uses a per-source index with a configurable prefix. |
| Weaviate | A Weaviate server on its HTTP and gRPC ports, optional API key and collection name. | Hybrid search is optional, with **Hybrid Alpha** from 0 (keyword only) to 1 (vector only); 0 is honoured. |
| Pinecone | A Pinecone API key and an index name. | Optional **Pinecone host** (`host:port` or `http(s)://host:port`) for Pinecone Local or a private endpoint; leave it empty for Pinecone cloud. |

**pgvector exact scan.** When the embedding is too large for an index, no index is created and every search compares against all rows. That is correct but slower on big sources. The source header then shows a Search Note ("Large embeddings (N): search uses exact scan, which is slower on big sources. Set a smaller Embedding size to get a faster index."). Setting an Embedding size of 2000 or less, where the model allows it, gets you an index.

**Search modes.** Keyword runs on SQLite FTS, vector on SQLite Vec, FAISS, Chroma, pgvector, zvec and Pinecone, hybrid on SQLite Hybrid. For other backends, or a mode a backend cannot run, the app says "Not available for this source" rather than pretending.

## Retrieval log

Every agent search writes one **Knowledge Retrieval Log** row (readable by System Manager and Huf Manager): source, agent, run id, a hash and a truncated, normalised copy of the query (200 characters), result count, top score, how many results the min score dropped, latency, the min score and top K used, and a **channel**:

| Channel | Written by |
|---|---|
| `agent` | An agent run (default; older rows read as agent). |
| `playground` | A search run from the playground. Excluded from the Overview unless included explicitly. |

Logging never fails a search. A source whose search fails three times within ten minutes is marked **Error** ("Search is not working: the search server could not be reached"). Fix the connection and re-check the source to bring it back.

## Score meanings and suggested minimums

Scores are described, never rescaled, and the scales differ by backend, so one number is not portable between sources.

| Backend | Score kind | Meaning | Suggested minimum |
|---|---|---|---|
| SQLite FTS | `bm25` | Keyword relevance, open-ended | none |
| SQLite Hybrid | `rank_fusion` | Rank fusion score, about 0.01 to 0.05 | none (no useful threshold) |
| SQLite Vec | `distance_inverse` | 1 / (1 + L2 distance), 0 to 1, not cosine | 0.53 |
| FAISS | `distance_inverse` | Same as above | 0.55 |
| Chroma | `cosine` | Cosine similarity, higher is closer | 0.45 |
| pgvector, Pinecone, Weaviate, Redis | `cosine` | Cosine similarity | none |
| zvec | follows its metric | cosine, `distance_inverse` (L2) or `inner_product` (not bounded to 1) | none |

The suggested minimums came from a 13-document test corpus with a Gemini embedding model: the value that kept every relevant passage and dropped most irrelevant ones. They are starting points. Check them in the playground against your own documents. The default min score is Off.
