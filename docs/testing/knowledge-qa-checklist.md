# Knowledge QA checklist

Click paths for checking the Knowledge redesign by hand. Use a bench site with one AI provider that has an embedding model (or accept Keyword only) and one agent. Do not use production keys in screenshots.

## Library and create flow

- [ ] Open **Knowledge** in the sidebar. Tabs Overview, Sources and Needs attention are shown; the Needs attention count matches the sidebar badge.
- [ ] Sources: use the health filters and the sort menu; cards show a status sentence.
- [ ] Create a source. The stepper shows Name, Search, Content, Test, Attach.
- [ ] Search step: choose Keyword, then Smart (only providers with a key appear; an Anthropic provider offers no embedding models), then External database (pick Chroma server; click Test connection; a private host such as 127.0.0.1 is refused with a plain message).
- [ ] As System Manager the refusal shows the `bench --site <site> set-config -p huf_knowledge_allowed_hosts ...` command; as a non-admin it does not.
- [ ] Attach step: "Search on demand" is pre-selected; "Always include" is the second choice; Finish without an agent works.

## Add content and preview

- [ ] Source page, Add content, Upload a text file, click **Preview chunks**: chunks and an estimated token count show; change chunk size and index; the source uses it.
- [ ] A zip shows as not previewable; a damaged PDF is named, other files still preview.
- [ ] Import progress shows "N of M"; Cancel and Retry failed work; progress is announced to a screen reader.
- [ ] Source page shows "tokens used for indexing" and a cost line after indexing.

## Playground

- [ ] Source > test page. Run a query; results show scores, snippets and document names.
- [ ] Select two sources: duplicate passages collapse.
- [ ] On a keyword source the Vector mode is disabled with a tooltip. On a hybrid source the min score slider uses fine steps.
- [ ] A suggested minimum appears for FAISS, SQLite Vec and Chroma; clicking it applies it.
- [ ] Token preview shows included and cut passages. Compare variant B shows A vs B. Apply to agent saves min score and mode on the agent's knowledge row.
- [ ] Stop the external database and search: the source is listed as failed, not "no results". Three failures within ten minutes flip the source to Error.

## Agent answers and citations

- [ ] Attach a source as **Always include**, ask a question it answers: the answer uses it (this was broken before).
- [ ] Attach as **Search on demand**: the agent calls the search tool and cites `[1]`.
- [ ] Type `#[Source name]` in a message: only that source is used.
- [ ] Open the Sources drawer from a citation: cited passages first, "Also retrieved (N)" below. Esc closes it and focus returns to the pill.
- [ ] Open the run: the Knowledge card shows Cited in answer, a cited or Not cited pill per passage, and any Skipped source with its reason.
- [ ] Ask something the documents do not cover: the agent says so and states no policy.

## Overview and Needs attention

- [ ] Overview: all six panels load. Playground searches do not change the retrieval numbers.
- [ ] Top missed queries groups "Refund timing?" and "refund timing" in one row.
- [ ] Break a document (or stop the worker): Needs attention shows it under Failed documents, Stalled or Misconfigured with one fix action; Retry re-queues it.

## Delete, security and settings

- [ ] Delete a local source: its `knowledge` files are gone from the site's private files. Delete an external one: only its collection, namespace or rows are removed.
- [ ] Deleting a source with ingestions and log rows succeeds (no "linked to" error).
- [ ] Advanced Config shows `********` for keys and passwords; saving without touching them keeps the secret. A user without System Manager or Huf Manager cannot see the field.
- [ ] A very long query (over 2000 characters) is cut, `top_k=500` is clamped to 50.
- [ ] With a Gemini provider the embedding model works (`gemini/` route); Embedding size accepts a value for OpenAI `text-embedding-3` and Gemini embedding models and is rejected for others.
- [ ] pgvector with more than 4000 dimensions shows the exact scan note on the source header.
- [ ] Pinecone host: with a Pinecone Local address set, Test connection says Connected.

## Accessibility

- [ ] Tab from page load: the first stop is a "Skip to main content" link, and the page has one main landmark and one level-1 heading.
- [ ] Open and close a dialog, sheet and drawer with the keyboard: focus returns to the control that opened it.
- [ ] Slider thumbs and comboboxes announce a name.
