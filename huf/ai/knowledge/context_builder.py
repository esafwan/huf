"""Build knowledge context for agent prompts."""

from typing import List, Dict, Any
import frappe

from .retriever import knowledge_search, get_mandatory_knowledge


def build_knowledge_context(
	agent_name: str,
	user_query: str,
	max_tokens: int = 4000,
) -> Dict[str, Any]:
	"""
	Build knowledge context to inject into agent prompt.
	
	This is called for mandatory knowledge sources before agent execution.
	
	Args:
		agent_name: Name of the agent
		user_query: The user's query (used for search)
		max_tokens: Maximum tokens for knowledge context
	
	Returns:
		Dict with 'context_text', 'sources_used', 'chunks_used', and
		'skipped' (list of {source, reason, detail} for Mandatory sources
		that were skipped due to permission denial or query-time failure).
	"""
	mandatory_sources = get_mandatory_knowledge(agent_name)

	try:
		from huf.ai.skills.loader import get_mandatory_skill_knowledge
		mandatory_sources += get_mandatory_skill_knowledge(agent_name)
	except Exception:
		pass

	if not mandatory_sources:
		return {
			"context_text": "",
			"sources_used": [],
			"chunks_used": [],
			"skipped": [],
		}

	all_chunks = []
	sources_used = []
	skipped_sources = []

	for source_config in mandatory_sources:
		source_name = source_config["knowledge_source"]
		max_chunks = source_config["max_chunks"]

		try:
			permission_denied = not frappe.has_permission("Knowledge Source", "read", source_name)
		except frappe.DoesNotExistError:
			# Dangling Mandatory link (Knowledge Source deleted): surface it
			# instead of failing the whole agent run.
			skipped_sources.append({
				"source": source_name,
				"reason": "not_found",
				"detail": "Mandatory Knowledge Source no longer exists.",
			})
			continue
		if permission_denied:
			skipped_sources.append({
				"source": source_name,
				"reason": "permission_denied",
				"detail": "Caller lacks read permission on this Mandatory Knowledge Source.",
			})
			continue

		try:
			search_errors = []
			results = knowledge_search(
				query=user_query,
				knowledge_source=source_name,
				top_k=max_chunks,
				ignore_permissions=True,  # read permission verified above
				error_sink=search_errors,
			)
			skipped_sources.extend(search_errors)

			if results:
				all_chunks.extend(results)
				sources_used.append(source_name)
			elif not search_errors:
				# Belt-and-suspenders (T-06): for similarity/vector backends,
				# a Mandatory source with chunks indexed should not silently
				# return zero results with no exception raised -- unlike
				# keyword (FTS) search, a vector query always returns its
				# nearest top_k regardless of true relevance, so a genuine
				# empty result there means the query itself failed (e.g. an
				# embedding call that fails without propagating under
				# certain process states) rather than "no matching content".
				# Scoped to vector-type backends only: FTS legitimately
				# returns zero rows when no term matches, which is correct
				# behaviour and must not be flagged.
				source_info = frappe.db.get_value(
					"Knowledge Source", source_name, ["total_chunks", "knowledge_type"], as_dict=True
				)
				vector_backends = {
					"sqlite_vec", "sqlite_hybrid", "chroma", "pgvector",
					"redis", "zvec", "weaviate", "faiss", "pinecone",
				}
				if (
					source_info
					and source_info.total_chunks
					and source_info.knowledge_type in vector_backends
				):
					skipped_sources.append({
						"source": source_name,
						"reason": "empty_result_suspected_failure",
						"detail": (
							f"Source has {source_info.total_chunks} indexed chunk(s) on a "
							f"'{source_info.knowledge_type}' backend but the query returned "
							"zero results with no exception raised; this may indicate a "
							"silent backend/provider failure rather than a genuine no-match "
							"(a similarity search should always return its nearest matches "
							"when the index is non-empty)."
						),
					})

		except Exception as e:
			frappe.log_error(title=frappe.get_traceback(), message=f"Knowledge context error for {source_name}")
			skipped_sources.append({
				"source": source_name,
				"reason": "query_error",
				"detail": str(e),
			})

	if not all_chunks:
		return {
			"context_text": "",
			"sources_used": [],
			"chunks_used": [],
			"skipped": skipped_sources,
		}
	
	# Build context text with source attribution
	context_parts = ["## Relevant Knowledge\n"]
	chunks_used = []
	estimated_tokens = 0
	
	for chunk in all_chunks:
		# Rough token estimation (4 chars per token)
		chunk_tokens = len(chunk["text"]) // 4
		
		if estimated_tokens + chunk_tokens > max_tokens:
			break
		
		context_parts.append(f"### {chunk.get('title', 'Source')}\n")
		context_parts.append(chunk["text"])
		context_parts.append("\n\n")
		
		chunks_used.append({
			"chunk_id": chunk["chunk_id"],
			"source": chunk["source"],
			"title": chunk.get("title"),
		})
		
		estimated_tokens += chunk_tokens
	
	return {
		"context_text": "".join(context_parts),
		"sources_used": sources_used,
		"chunks_used": chunks_used,
		"skipped": skipped_sources,
	}


def inject_knowledge_context(
	prompt: str,
	knowledge_context: Dict[str, Any],
) -> str:
	"""
	Inject knowledge context into the agent prompt.
	
	Places knowledge before the user's message.
	"""
	if not knowledge_context.get("context_text"):
		return prompt
	
	context_text = knowledge_context["context_text"]
	
	# Insert context before the prompt
	return f"{context_text}\n---\n\n{prompt}"
