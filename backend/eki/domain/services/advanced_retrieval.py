"""ACL-first hybrid retrieval with bounded optional model stages and safe degradation."""

import asyncio
import math
import time
from collections import Counter

from eki.domain.acl import allowed_scopes
from eki.domain.models import (
    RetrievalOptions,
    RetrievalResult,
    RetrievalTrace,
    Role,
    Scope,
    ScoredChunk,
)
from eki.domain.ports import (
    EmbedderPort,
    LexicalIndexPort,
    QueryRewriterPort,
    RerankerPort,
    VectorIndexPort,
)


def _authorized(hits: list[ScoredChunk], scopes: set[Scope]) -> list[ScoredChunk]:
    return [h for h in hits if h.chunk.scope in scopes and math.isfinite(h.score)]


def reciprocal_rank_fusion(lists: list[list[ScoredChunk]], rank_constant: int) -> list[ScoredChunk]:
    """Each unique chunk contributes at most once per ranking, independent of score scale."""
    merged: dict[str, ScoredChunk] = {}
    for hits in lists:
        seen: set[str] = set()
        for hit in hits:
            cid = hit.chunk.chunk_id
            if cid in seen:
                continue
            seen.add(cid)
            if cid not in merged:
                merged[cid] = ScoredChunk(chunk=hit.chunk, score=0, score_kind="rrf")
            target = merged[cid]
            target.score += 1 / (rank_constant + len(seen))
            if hit.score_kind == "cosine":
                previous = target.dense_score if target.dense_score is not None else -1
                target.dense_score = max(previous, hit.score)
            elif hit.score_kind == "bm25":
                target.lexical_score = max(target.lexical_score or 0, hit.score)
    return sorted(merged.values(), key=lambda hit: (-hit.score, hit.chunk.chunk_id))


def retrieve_candidates(
    queries: list[str],
    role: Role,
    *,
    embedder: EmbedderPort,
    index: VectorIndexPort,
    lexical: LexicalIndexPort | None,
    options: RetrievalOptions,
) -> tuple[list[ScoredChunk], list[ScoredChunk], list[str]]:
    """Blocking I/O is run in a worker by the async orchestration layer."""
    scopes = allowed_scopes(role)
    if not scopes or not queries:
        return [], [], []
    if options.mode == "hybrid" and lexical is not None:
        if lexical.index_version != index.index_version:
            raise ValueError("Lexical and vector snapshots must have the same version")
    vectors = embedder.embed(queries)
    if len(vectors) != len(queries):
        raise ValueError("Embedder did not return one vector per query")
    dense_lists = [
        _authorized(index.search(vector, scopes, options.candidate_k), scopes) for vector in vectors
    ]
    original_dense = dense_lists[0]
    if options.mode == "dense":
        return original_dense, original_dense, []
    if lexical is None:
        return original_dense, original_dense, ["lexical_unavailable"]
    try:
        lexical_lists = [
            _authorized(lexical.search(query, scopes, options.candidate_k), scopes)
            for query in queries
        ]
    except Exception:  # noqa: BLE001 - degrade without logging query contents or provider errors
        return original_dense, original_dense, ["lexical_failed"]
    return reciprocal_rank_fusion(dense_lists + lexical_lists, options.rrf_k), original_dense, []


def context_cost(hit: ScoredChunk) -> int:
    c = hit.chunk
    return len(f"[{c.doc_id} | {c.page_or_section}] {c.title}\n{c.text}") + 7


def pack_context(
    hits: list[ScoredChunk], options: RetrievalOptions, top_k: int
) -> list[ScoredChunk]:
    """Keep complete chunks; never invent or summarize source material to fit the budget."""
    selected: list[ScoredChunk] = []
    seen_text: set[str] = set()
    per_doc: Counter[str] = Counter()
    remaining = options.max_context_chars
    for hit in hits:
        text_key = " ".join(hit.chunk.text.split()).casefold()
        cost = context_cost(hit)
        if (
            not text_key
            or text_key in seen_text
            or cost > remaining
            or per_doc[hit.chunk.doc_id] >= options.max_chunks_per_doc
        ):
            continue
        selected.append(hit)
        seen_text.add(text_key)
        per_doc[hit.chunk.doc_id] += 1
        remaining -= cost
        if len(selected) >= top_k:
            break
    return selected


async def retrieve_context(
    question: str,
    role: Role,
    *,
    embedder: EmbedderPort,
    index: VectorIndexPort,
    lexical: LexicalIndexPort | None,
    rewriter: QueryRewriterPort | None,
    reranker: RerankerPort | None,
    options: RetrievalOptions,
    top_k: int,
    min_dense_score: float,
) -> RetrievalResult:
    trace = RetrievalTrace(mode=options.mode)
    result = RetrievalResult(trace=trace)
    original = question.strip()
    if not allowed_scopes(role) or not original or top_k <= 0:
        return result
    if len(original) > options.max_query_chars:
        trace.fallbacks.append("query_too_long")
        return result
    queries = [original]

    def usage(adapter):
        llm = getattr(adapter, "llm", None)
        tokens_in = getattr(llm, "last_tokens_in", 0)
        tokens_out = getattr(llm, "last_tokens_out", 0)
        trace.tokens_in += tokens_in if type(tokens_in) is int and tokens_in >= 0 else 0
        trace.tokens_out += tokens_out if type(tokens_out) is int and tokens_out >= 0 else 0

    if options.mode == "hybrid" and options.rewrite and options.max_rewrites:
        start = time.perf_counter()
        if rewriter is None:
            trace.fallbacks.append("rewrite_unavailable")
        else:
            try:
                variants = await asyncio.wait_for(
                    rewriter.rewrite(original, options.max_rewrites), options.rewrite_timeout_s
                )
                usage(rewriter)
                for variant in variants:
                    if not isinstance(variant, str):
                        continue
                    variant = " ".join(variant.split())
                    if (
                        variant
                        and len(variant) <= options.max_query_chars
                        and variant.casefold() not in {q.casefold() for q in queries}
                    ):
                        queries.append(variant)
                    if len(queries) >= 1 + options.max_rewrites:
                        break
            except Exception:  # noqa: BLE001
                trace.fallbacks.append("rewrite_failed")
        trace.stage_ms["rewrite"] = int((time.perf_counter() - start) * 1000)
    trace.query_count = len(queries)

    start = time.perf_counter()
    try:
        hits, dense, fallbacks = await asyncio.wait_for(
            asyncio.to_thread(
                retrieve_candidates,
                queries,
                role,
                embedder=embedder,
                index=index,
                lexical=lexical,
                options=options,
            ),
            options.retrieval_timeout_s,
        )
        trace.fallbacks.extend(fallbacks)
    except Exception:  # noqa: BLE001 - no generation without successful authorized retrieval
        trace.fallbacks.append("retrieval_failed")
        hits, dense = [], []
    trace.stage_ms["retrieval"] = int((time.perf_counter() - start) * 1000)
    trace.candidates = len(hits)

    # The conservative fallback uses ORIGINAL-query cosine, never RRF/BM25 or rewrite similarity.
    eligible = [h for h in dense if h.score >= min_dense_score]
    if options.rerank and hits:
        start = time.perf_counter()
        if reranker is None:
            trace.fallbacks.append("rerank_unavailable")
        else:
            try:
                pool = hits[: options.rerank_candidates]
                grades = await asyncio.wait_for(
                    reranker.rerank(original, pool), options.rerank_timeout_s
                )
                usage(reranker)
                expected = {h.chunk.chunk_id for h in pool}
                if set(grades) != expected or any(
                    type(g) is not int or not 0 <= g <= 3 for g in grades.values()
                ):
                    raise ValueError("Invalid reranker output")
                eligible = [
                    h.model_copy(update={"relevance_grade": grades[h.chunk.chunk_id]})
                    for h in pool
                    if grades[h.chunk.chunk_id] >= options.min_relevance_grade
                ]
                eligible.sort(key=lambda h: (-h.relevance_grade, -h.score, h.chunk.chunk_id))
                trace.reranked = True
            except Exception:  # noqa: BLE001
                trace.fallbacks.append("rerank_failed")
        trace.stage_ms["rerank"] = int((time.perf_counter() - start) * 1000)
    elif options.mode == "hybrid" and hits:
        # Preserve hybrid ordering but only use evidence admitted by original-query dense scores.
        admitted = {h.chunk.chunk_id for h in eligible}
        eligible = [h for h in hits if h.chunk.chunk_id in admitted]
    result.hits = pack_context(_authorized(eligible, allowed_scopes(role)), options, top_k)
    trace.context_chunks = len(result.hits)
    trace.context_chars = sum(context_cost(h) for h in result.hits)
    return result
