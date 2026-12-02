# Knowledge

Knowledge lets your agents answer from your own documents. You collect files, web pages and text into a **Knowledge Source**; Huf extracts the text, splits it into chunks, embeds them and stores them in the source's vector backend. Agents attached to the source search it at run time and cite what they found.

![Knowledge library](../screenshots/knowledge/01-library.png)

## Use it

1. Open **Knowledge** from the sidebar. The library lists your sources; create one (name, embedding model, backend).
2. Open a source. It is a single page with no tabs: documents, an ask box, import progress, settings and history.
3. Click **Add content** and pick a way in (below).
4. Watch the import progress, fix anything that needs attention, then ask a question to check the result.
5. Connect the source to an agent (the "Connect to an agent" step on the source page).

![A source that is ready](../screenshots/knowledge/02-source-ready.png)

### Add content

![Add content dialog](../screenshots/knowledge/03-add-content.png)

The dialog offers **Upload files**, **Web page**, **Text** and **Connect storage**. Bulk file sources:

| Source | What it does |
|---|---|
| Upload | Pick or drop several files at once. |
| Zip | Upload a `.zip`; nested zips are expanded up to 3 levels deep. |
| Server folder (Directory) | Import a folder on the Huf server. System Manager only, and only under configured roots (see Configuration). |
| Amazon S3 / Cloudflare R2 | Import everything under a bucket and prefix. Works with any S3-compatible store through a custom endpoint. |
| SFTP | Import from a remote path of an enabled SSH Connection that has its host key enrolled. |

Only the kinds that are usable on your site appear: Directory needs configured roots, S3 needs active S3 settings, SFTP needs an enabled SSH Connection. Supported file types by default: `.pdf .docx .xlsx .pptx .txt .md .markdown .html .htm`.

### Live progress, retry and cancel

![Import progress](../screenshots/knowledge/04-import-progress.png)

Each import creates a **Knowledge Ingestion** batch. It first shows **Scanning** (listing and fetching the files), then **Queued**, **Running** and a final state: Completed, Completed with Errors, Failed or Cancelled. The page polls and shows "N of M" while importing. Per-file status is Pending, Processing, Indexed, Error or Skipped.

- **Cancel** stops the batch at the next slice boundary; files already indexed stay indexed.
- **Retry failed** puts Error rows back to Pending and re-runs them. Rows are reused, never duplicated. Skipped "No Text" rows are only retried when the file still exists.
- A single failed document can also be reprocessed from the document list.
- Only one import (Scanning, Queued or Running) can be active per source at a time.
- Re-importing the same item with changed content re-indexes the same row (old chunks are replaced); unchanged content is skipped.

### Ask and citations

![Ask with citations](../screenshots/knowledge/05-ask-citations.png)

Use the ask field at the top of the source ("Ask a question or search these documents") to run a test search. Results show the matching chunks with match labels, highlighted snippets and the document they came from. For PDFs the citation includes the page number. Use this to confirm a source is retrievable before connecting it to an agent.

## How Knowledge works

![Knowledge sections](../screenshots/knowledge/01-library.png)

Knowledge has three sections, shown as tabs at the top of the Knowledge page:

| Section | Address | What it is for |
|---|---|---|
| **Overview** | `/knowledge/overview` | Health of your sources, the ingestion queue, retrieval quality, usage and cost by agent, citation hit-rate and top missed queries. |
| **Sources** | `/knowledge` | The library: one card per source, with a status sentence. Filter by health and sort (for example "Needs attention first"). |
| **Needs attention** | `/knowledge/needs-attention` | The Problems page. Documents that failed or stalled, and sources that are misconfigured, grouped by cause with one fix action each (for example Retry). The count on the tab matches the badge in the sidebar. |

### Create a source

Create a source from the library. The dialog has five steps: **Name**, **Search**, **Content**, **Test** and **Attach**.

- **Search** asks "How should we search?" with three choices:
  - **Keyword**: matches the words people type. Works instantly with no setup (SQLite full-text search).
  - **Smart** (recommended): understands questions and meaning. You pick an AI provider and an embedding model. Only providers that are set up (an API key, or a base URL for a local model) are offered. See [Knowledge administration](knowledge-admin.md#embedding-models).
  - **External database**: keeps the index in a vector database you already run (Chroma server, pgvector, Redis, Weaviate, Pinecone). A **Test connection** button checks the connection before anything is saved.
- **Attach** is optional. Pick an agent and how it uses the source:
  - **Search on demand** (recommended; stored as mode Optional): the agent decides when to look things up and cites its sources. Best for large or mixed content.
  - **Always include** (stored as mode Mandatory): the top passages are added to every message. Best for short, always-relevant policies. If the source cannot be searched for a run, it is skipped and the run still goes ahead; the run records that it was skipped.
- Finishing without an agent just keeps the source.

### Preview chunks before indexing

In **Add content**, uploaded files and pasted text have a **Preview chunks** button. It shows how the text will be split (chunk size and overlap can be changed, and the choice is applied when you index) with an estimated token count. Details:

- Chunk size is limited to 100 to 4096 and at most 40 chunks are shown per file; the dialog says when the list is truncated.
- Zip archives cannot be previewed; add them directly.
- A file that produced no text, or a damaged PDF, is named as such. One bad file does not block the preview of the others.

### Playground

Open a source and choose its test page (`/knowledge/<source>/test`) to tune search before you connect it to an agent. It runs the same search code an agent uses.

- Controls: **Query**, **Sources** (one or several), **Document filter** (document name contains), **Mode** (keyword, vector or hybrid; a mode the source cannot run is disabled with a tooltip), **Top K** (1 to 20) and **Min score**.
- Results from several sources are de-duplicated, with a deterministic tie-break. Scores are shown on each source's own scale (see [score meanings](knowledge-admin.md#score-meanings-and-suggested-minimums)).
- A **Suggested minimum** is shown when we have one for the source's backend. It is a suggestion, applied only when you click it.
- **Token preview** shows which passages would fit in the agent's token budget (4 characters are counted as one token).
- **Compare variant B** runs a second set of settings side by side (A vs B).
- **Apply to agent** saves the tuned min score and mode on an agent's knowledge row.
- If a source fails to search, the playground lists it as failed instead of showing "no results".
- Playground searches are logged with channel `playground`, so they stay out of the Overview numbers unless you ask for them.

### Overview

The Overview panels are: **Knowledge health**, **Ingestion queue**, **Retrieval quality**, **Usage and cost by agent**, **Citation hit-rate** (including "Retrieved, never cited") and **Top missed queries**. A panel that cannot be computed says why instead of showing zeros. Retrieval numbers count agent searches only by default. A search counts as a miss when it returns nothing or its top score is under the backend's floor (see the score table); for keyword (BM25) and hybrid sources only empty results count as misses, because their scores have no absolute meaning. Missed queries are grouped by normalised query (case, punctuation and spacing are ignored) across sources.

### Citations and the Sources drawer

When an agent answers from knowledge, passages are labelled `[1]`, `[2]`, and so on, and the model is told to cite with exactly those numbers and not to write its own Sources list. After the answer is produced, Huf checks it against the passages actually retrieved:

- Renumbered markers are repaired where it is safe, and a trailing "Sources:" list written by the model is dropped from the displayed text (the stored raw answer is unchanged).
- A passage can count as cited by file name when the answer names the document without a marker; it is shown as "Cited by file name".
- If nothing relevant is found, the agent is told "The documents do not cover this" and must not state a policy it did not find.

Open the Sources drawer from a citation pill or the sources footer. **Cited passages come first**; the rest are under **Also retrieved (N)**. The run's Knowledge card lists every retrieved passage with its score and a **cited** or **Not cited** pill, and shows any source that was **Skipped** with the reason (for example no read permission, or the search failed).

### Always include vs Search when relevant

| Mode | Stored as | When it searches | Typical use |
|---|---|---|---|
| Always include | Mandatory | Before every reply: the top passages (up to the row's max chunks) are added to the prompt, within the knowledge token budget. | Short, always-relevant policies. |
| Search when relevant ("Search on demand" in the create dialog) | Optional | The agent calls the `knowledge_search` tool when it decides it needs it. | Large or mixed content. |

Each row on the agent can also be switched off (`enabled`) and can carry its own **min score** and **search mode**, which the playground's **Apply to agent** fills in. Both modes honour the permissions of the person running the agent: a source they cannot read is skipped, not read on the agent owner's behalf.

### Limit a question to a source with `#`

Write `#[Source name]` in a message to limit that question to the named source(s), for example `What is the refund window? #[Returns policy]`. Always-include sources that are not named are not injected for that question, and the search tool is told not to answer from anything else. Up to 10 mentions are read per message, and a name can be at most 140 characters.

### Embedding usage

Each source page shows how many tokens were sent to the embedding model while indexing it and an estimated cost in USD. The cost is estimated from the model's list price when it is known; otherwise it is 0.

For embedding model rules, delete behaviour, security, external backends, the retrieval log and score meanings, see [Knowledge administration](knowledge-admin.md). For QA click paths see [the Knowledge QA checklist](../testing/knowledge-qa-checklist.md).

## Configuration

Set these in `site_config.json` (all optional):

| Key | Default | Meaning |
|---|---|---|
| `huf_bulk_directory_roots` | none (Directory disabled) | List of absolute paths. A Server folder import must resolve under one of them. |
| `huf_bulk_max_files` | 1000 | Maximum files per import. |
| `huf_bulk_max_file_mb` | 50 | Files larger than this are skipped as Too Large. |
| `huf_bulk_max_uncompressed_mb` | 1024 | Total uncompressed size allowed for a zip (including nested zips). |
| `huf_bulk_allowed_extensions` | see list above | Override the accepted extensions. |

**S3 / Cloudflare R2** uses an **Integration Settings** record with service `S3` and `is_active` set. Credential keys:

| Key | Required | Notes |
|---|---|---|
| `access_key_id` | yes | |
| `secret_access_key` | yes | |
| `endpoint_url` | no | Set for R2, MinIO or any S3-compatible store. Switches to path-style addressing. |
| `region` | no | Defaults to `auto` when `endpoint_url` is set, otherwise `us-east-1`. |

For R2 use `https://<account-id>.r2.cloudflarestorage.com` as the endpoint. The S3 option is also offered if the `S3_ACCESS_KEY_ID` environment variable is set.

On pgvector, embeddings of up to 2000 dimensions use a standard HNSW index; larger ones (for example 3072-dimension models) use a half-precision (`halfvec`) HNSW index, supported up to 4000 dimensions.

![Source settings](../screenshots/knowledge/06-settings.png)

## Skipped reasons

A skipped file is not an error. Each carries a reason:

| Reason | Meaning |
|---|---|
| Duplicate | Same checksum as another file in the same import. |
| Unchanged | Already indexed with the same checksum. |
| No Text | Empty (zero-byte) file, or a file that produced no text or chunks. |
| Too Large | Over `huf_bulk_max_file_mb`. |
| Unsupported | Extension not in the allowed list. |
| Unsafe | A zip member that was blocked (see Safety). |

Use the **Skipped** and **Needs attention** filters on the document list to review them.

## Limits

- One source indexes one document at a time (about 3 to 10 seconds per document, so 1000 documents take roughly 1 to 3 hours). Shard very large collections across several sources.
- A Scanning import with no heartbeat for 20 minutes is failed automatically; a worker that dies mid-import is recovered by a one-minute sweeper that re-queues stalled work.
- A file is attempted at most 5 times.

## Safety

- **Zip bomb**: the declared size is pre-checked and the bytes actually written are counted against `huf_bulk_max_uncompressed_mb` (declared sizes can lie). Exceeding it aborts the import and discards the extracted files. The number of entries is also capped.
- **Zip-slip**: members with absolute paths, drive letters, `..` traversal or NUL bytes are blocked, and each target is re-checked to be inside the extraction folder.
- **Symlinks and encrypted members** in zips are blocked; folder imports never follow symlinks and skip anything whose real path leaves the root.
- Blocked members are recorded as Skipped with reason Unsafe so you can see them.
- **Unsupported, oversize and empty files** are skipped rather than extracted or failed.
- Server folder imports are admin-only and need explicit roots; with none configured the option is off.
- The ingestion record stores only non-secret config (bucket, prefix, connection name, path).

See [the bulk ingestion contract](../bulk-ingestion-contract.md) for the full API and status contract.
