import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest
from eki.adapters.index.bm25 import Bm25Index
from eki.adapters.llm.retrieval import LLMQueryRewriter, LLMReranker
from eki.domain.models import Chunk, RetrievalOptions, Role, Scope, ScoredChunk
from eki.domain.services.advanced_retrieval import (
    context_cost,
    pack_context,
    reciprocal_rank_fusion,
    retrieve_candidates,
    retrieve_context,
)
from eki.domain.services.qa import answer_question


def hit(cid="IT-001#000", scope=Scope.IT, text="VPN incident ERR-742", score=0.8):
    return ScoredChunk(
        chunk=Chunk(
            chunk_id=cid,
            doc_id=cid.split("#")[0],
            scope=scope,
            text=text,
            title="Procédure",
            page_or_section="section Accès",
            position=0,
        ),
        score=score,
    )


def runtime(hits):
    embedder = Mock()
    embedder.embed.side_effect = lambda queries: [[1.0] for _ in queries]
    index = Mock(index_version="snapshot-v1")
    index.search.return_value = hits
    lexical = Bm25Index([h.chunk for h in hits], "snapshot-v1")
    return embedder, index, lexical


def test_bm25_exact_ids_accents_and_scope_statistics():
    public = hit("PUB-001#000", Scope.PUBLIC, "Détails de la procédure congés ERR-742")
    private = hit("RH-001#000", Scope.RH, "ERR-742 salaire secret")
    index = Bm25Index([public.chunk, private.chunk], "v1")
    results = index.search("conges ERR-742", {Scope.PUBLIC}, 10)
    assert [r.chunk.chunk_id for r in results] == [public.chunk.chunk_id]
    assert results[0].score_kind == "bm25"
    isolated = Bm25Index([public.chunk], "v1").search(
        "conges ERR-742", {Scope.PUBLIC}, 10
    )
    assert (
        results[0].score == isolated[0].score
    )  # Hidden documents cannot affect role-local IDF.
    assert index.search("inexistant", {Scope.PUBLIC}, 10) == []
    assert index.search("ERR-742", set(), 10) == []


def test_bm25_refuses_ambiguous_chunk_ids():
    with pytest.raises(ValueError, match="Duplicate"):
        Bm25Index([hit().chunk, hit(scope=Scope.RH).chunk], "v1")


def test_rrf_ignores_raw_scale_and_deduplicates_each_ranking():
    a, b = hit("IT-A#0", score=0.01), hit("IT-B#0", score=0.9)
    keyword_b = b.model_copy(update={"score": 99999, "score_kind": "bm25"})
    merged = reciprocal_rank_fusion([[a, a, b], [keyword_b]], 60)
    assert merged[0].chunk.chunk_id == b.chunk.chunk_id
    assert merged[0].score == pytest.approx(1 / 62 + 1 / 61)
    assert merged[0].dense_score == 0.9 and merged[0].lexical_score == 99999
    assert merged[0].score_kind == "rrf"
    assert merged[1].score == pytest.approx(1 / 61)


def test_hybrid_recovers_lexical_candidate_missing_from_dense():
    dense, exact = (
        hit("IT-DENSE#0", text="connexion réseau"),
        hit("IT-EXACT#0", text="ERR-742"),
    )
    embedder, index, _ = runtime([dense])
    lexical = Bm25Index([dense.chunk, exact.chunk], index.index_version)
    results, _, _ = retrieve_candidates(
        ["ERR-742"],
        Role.IT,
        embedder=embedder,
        index=index,
        lexical=lexical,
        options=RetrievalOptions(),
    )
    assert {h.chunk.chunk_id for h in results} == {
        dense.chunk.chunk_id,
        exact.chunk.chunk_id,
    }
    assert all(h.score_kind == "rrf" for h in results)


async def test_acl_filters_before_reranking_even_when_indexes_misbehave():
    allowed, secret = hit(), hit("RH-001#0", Scope.RH, "SECRET RH")
    embedder, index, lexical = runtime([allowed, secret])
    lexical.search = Mock(return_value=[secret, allowed])
    reranker = Mock()
    reranker.rerank = AsyncMock(return_value={allowed.chunk.chunk_id: 3})
    result = await retrieve_context(
        "VPN",
        Role.IT,
        embedder=embedder,
        index=index,
        lexical=lexical,
        rewriter=None,
        reranker=reranker,
        options=RetrievalOptions(rewrite=False),
        top_k=5,
        min_dense_score=0.99,
    )
    assert [h.chunk.chunk_id for h in result.hits] == [allowed.chunk.chunk_id]
    assert result.trace.reranked
    assert {h.chunk.scope for h in reranker.rerank.call_args.args[1]} == {Scope.IT}
    assert index.search.call_args.args[1] == {Scope.PUBLIC, Scope.IT}
    assert lexical.search.call_args.args[1] == {Scope.PUBLIC, Scope.IT}


async def test_rewrites_bounded_deduplicated_original_retained():
    embedder, index, lexical = runtime([hit()])
    rewriter = Mock()
    rewriter.rewrite = AsyncMock(
        return_value=["VPN", "  réseau  distant ", "x" * 2100, "tunnel", "extra"]
    )
    result = await retrieve_context(
        "VPN",
        Role.IT,
        embedder=embedder,
        index=index,
        lexical=lexical,
        rewriter=rewriter,
        reranker=None,
        options=RetrievalOptions(rerank=False),
        top_k=3,
        min_dense_score=0.35,
    )
    assert embedder.embed.call_args.args[0] == ["VPN", "réseau distant", "tunnel"]
    assert result.trace.query_count == 3


@pytest.mark.parametrize("failure", ["malformed", "timeout"])
async def test_rewrite_failure_uses_original(failure):
    embedder, index, lexical = runtime([hit()])
    rewriter = Mock()
    if failure == "malformed":
        rewriter.rewrite = AsyncMock(side_effect=ValueError("invalid JSON"))
    else:

        async def slow(*args):
            await asyncio.sleep(1)

        rewriter.rewrite = slow
    result = await retrieve_context(
        "VPN",
        Role.IT,
        embedder=embedder,
        index=index,
        lexical=lexical,
        rewriter=rewriter,
        reranker=None,
        options=RetrievalOptions(rerank=False, rewrite_timeout_s=0.01),
        top_k=3,
        min_dense_score=0.35,
    )
    assert embedder.embed.call_args.args[0] == ["VPN"]
    assert "rewrite_failed" in result.trace.fallbacks and result.hits


@pytest.mark.parametrize(
    "grades", [{"RH-secret": 3}, {}, {"IT-001#000": 4}, {"IT-001#000": True}]
)
async def test_reranker_invalid_ids_or_grades_fall_back_to_original_dense(grades):
    embedder, index, lexical = runtime([hit(score=0.1)])
    reranker = Mock(rerank=AsyncMock(return_value=grades))
    result = await retrieve_context(
        "ERR-742",
        Role.IT,
        embedder=embedder,
        index=index,
        lexical=lexical,
        rewriter=None,
        reranker=reranker,
        options=RetrievalOptions(rewrite=False),
        top_k=3,
        min_dense_score=0.35,
    )
    assert (
        not result.hits
    )  # A high lexical rank must not bypass the cosine fallback gate.
    assert "rerank_failed" in result.trace.fallbacks


async def test_valid_reranker_rejection_does_not_fall_back_to_dense():
    embedder, index, lexical = runtime([hit(score=0.99)])
    result = await retrieve_context(
        "VPN",
        Role.IT,
        embedder=embedder,
        index=index,
        lexical=lexical,
        rewriter=None,
        reranker=Mock(rerank=AsyncMock(return_value={"IT-001#000": 0})),
        options=RetrievalOptions(rewrite=False),
        top_k=3,
        min_dense_score=0.35,
    )
    assert result.hits == [] and result.trace.reranked


def test_context_budget_dedup_and_document_diversity():
    a = hit(text="Premier extrait")
    duplicate = hit("IT-002#0", text=" Premier   extrait ")
    sibling = hit("IT-001#1", text="Deuxième extrait")
    distinct = hit("IT-003#0", text="Autre document")
    huge = hit("IT-HUGE#0", text="x" * 2000)
    options = RetrievalOptions(max_context_chars=256, max_chunks_per_doc=1)
    selected = pack_context([huge, a, duplicate, sibling, distinct], options, 5)
    assert [h.chunk.doc_id for h in selected] == ["IT-001", "IT-003"]
    assert sum(context_cost(h) for h in selected) <= 256


async def test_unknown_role_and_oversized_query_never_call_models_or_indexes():
    embedder, index, lexical = runtime([hit()])
    for role, query in [("unknown", "VPN"), (Role.IT, "x" * 2001), (Role.IT, " ")]:
        result = await retrieve_context(
            query,
            role,
            embedder=embedder,
            index=index,
            lexical=lexical,
            rewriter=None,
            reranker=None,
            options=RetrievalOptions(),
            top_k=3,
            min_dense_score=0,
        )
        assert not result.hits
    embedder.embed.assert_not_called()
    index.search.assert_not_called()


async def test_snapshot_mismatch_fails_closed():
    embedder, index, lexical = runtime([hit()])
    lexical.index_version = "different"
    result = await retrieve_context(
        "VPN",
        Role.IT,
        embedder=embedder,
        index=index,
        lexical=lexical,
        rewriter=None,
        reranker=None,
        options=RetrievalOptions(rewrite=False, rerank=False),
        top_k=3,
        min_dense_score=0,
    )
    assert not result.hits and "retrieval_failed" in result.trace.fallbacks
    embedder.embed.assert_not_called()


async def test_llm_adapters_validate_json_and_ids():
    llm = Mock(generate=AsyncMock(return_value='{"queries":["connexion VPN"]}'))
    assert await LLMQueryRewriter(llm).rewrite("VPN", 2) == ["connexion VPN"]
    llm.generate.return_value = '{"queries":["VPN"],"scope":"rh"}'
    with pytest.raises(ValueError):
        await LLMQueryRewriter(llm).rewrite("VPN", 2)
    llm.generate.return_value = '{"results":[{"chunk_id":"RH-secret","grade":3}]}'
    with pytest.raises(ValueError):
        await LLMReranker(llm).rerank("VPN", [hit()])
    llm.generate.return_value = '{"results":[{"chunk_id":"IT-001#000","grade":3}]}'
    assert await LLMReranker(llm).rerank("VPN", [hit()]) == {"IT-001#000": 3}
    payload = json.loads(llm.generate.call_args.args[1])
    assert payload["question"] == "VPN" and len(payload["excerpts"]) == 1


async def test_hybrid_answer_uses_reranker_grade_not_rrf_cosine_threshold():
    embedder, index, lexical = runtime([hit(score=0.1)])
    llm = Mock(model_version="test:answer", last_tokens_in=10, last_tokens_out=5)
    llm.generate = AsyncMock(return_value="Utiliser le VPN [IT-001 | section Accès].")
    result = await answer_question(
        "VPN",
        Role.IT,
        embedder=embedder,
        index=index,
        lexical=lexical,
        llm=llm,
        top_k=3,
        min_score=0.35,
        retrieval_options=RetrievalOptions(rewrite=False),
        reranker=Mock(rerank=AsyncMock(return_value={"IT-001#000": 3})),
    )
    assert not result.abstained and result.retrieval_trace.reranked
    assert result.tokens_in == 10 and result.tokens_out == 5
    assert "VPN" not in result.retrieval_trace.model_dump_json()


async def test_mixed_valid_and_invalid_citations_abstain():
    embedder, index, _ = runtime([hit()])
    llm = Mock(model_version="test", last_tokens_in=0, last_tokens_out=0)
    llm.generate = AsyncMock(
        return_value="VPN [IT-001 | section Accès]. Secret [RH-999 | page 1]."
    )
    result = await answer_question(
        "VPN",
        Role.IT,
        embedder=embedder,
        index=index,
        llm=llm,
        top_k=3,
        min_score=0.35,
    )
    assert result.abstained and result.citations == []


async def test_generation_timeout_abstains():
    embedder, index, _ = runtime([hit()])

    async def slow(*args):
        await asyncio.sleep(1)

    llm = Mock(model_version="test", generate=slow)
    result = await answer_question(
        "VPN",
        Role.IT,
        embedder=embedder,
        index=index,
        llm=llm,
        top_k=3,
        min_score=0.35,
        retrieval_options=RetrievalOptions(
            mode="dense",
            rewrite=False,
            rerank=False,
            generation_timeout_s=0.01,
        ),
    )
    assert result.abstained and "generation_failed" in result.retrieval_trace.fallbacks
    assert result.tokens_in == result.tokens_out == 0


async def test_reranker_timeout_retains_only_original_dense_evidence():
    embedder, index, lexical = runtime([hit()])

    async def slow(*args):
        await asyncio.sleep(1)

    result = await retrieve_context(
        "VPN",
        Role.IT,
        embedder=embedder,
        index=index,
        lexical=lexical,
        rewriter=None,
        reranker=Mock(rerank=slow),
        options=RetrievalOptions(rewrite=False, rerank_timeout_s=0.01),
        top_k=3,
        min_dense_score=0.35,
    )
    assert result.hits[0].score_kind == "cosine"
    assert "rerank_failed" in result.trace.fallbacks


async def test_retrieval_timeout_returns_no_context():
    import time

    embedder, index, lexical = runtime([hit()])

    def slow(*args):
        time.sleep(0.05)
        return [[1.0]]

    embedder.embed.side_effect = slow
    result = await retrieve_context(
        "VPN",
        Role.IT,
        embedder=embedder,
        index=index,
        lexical=lexical,
        rewriter=None,
        reranker=None,
        options=RetrievalOptions(rewrite=False, rerank=False, retrieval_timeout_s=0.01),
        top_k=3,
        min_dense_score=0.35,
    )
    assert not result.hits and "retrieval_failed" in result.trace.fallbacks


def test_lexical_failure_keeps_original_dense():
    embedder, index, lexical = runtime([hit()])
    lexical.search = Mock(side_effect=RuntimeError("unavailable"))
    candidates, dense, fallbacks = retrieve_candidates(
        ["VPN"],
        Role.IT,
        embedder=embedder,
        index=index,
        lexical=lexical,
        options=RetrievalOptions(),
    )
    assert candidates == dense and candidates[0].score_kind == "cosine"
    assert fallbacks == ["lexical_failed"]


def test_cli_hybrid_search_reloads_snapshot_and_rejects_model_mismatch(
    built_index, tmp_path
):
    from eki.cli import app
    from typer.testing import CliRunner

    index, _ = built_index
    index_dir = tmp_path / "index"
    index.save(index_dir, extra_manifest={"embedding_model": "fake:hashed-bow"})
    config = tmp_path / "runtime.yaml"
    config.write_text(
        f'index_dir: "{index_dir.as_posix()}"\nembedding_model: fake:test\n'
        "retrieval:\n  mode: hybrid\n  rewrite: false\n  rerank: false\n",
        encoding="utf-8",
    )
    runner = CliRunner()
    result = runner.invoke(
        app, ["search", "VPN", "--role", "it", "--config", str(config)]
    )
    assert result.exit_code == 0, result.output
    assert (
        "(rrf)" in result.output
        and "IT-001" in result.output
        and "RH-001" not in result.output
    )
    index.save(
        index_dir, extra_manifest={"embedding_model": "other-model-with-same-dims"}
    )
    result = runner.invoke(app, ["search", "VPN", "--config", str(config)])
    assert result.exit_code == 2 and "differs from the snapshot" in result.output
