import pytest
from eki.adapters.llm.pydantic_ai import PydanticAILLM, build_model
from eki.domain.models import Role, Scope
from eki.domain.services.qa import ABSTAIN_TOKEN, answer_question, parse_citations
from eki.domain.services.retrieval import retrieve
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

CONGES_Q = "combien de jours de congés annuels payés pour un salarié ?"


def test_rh_question_as_it_role_never_returns_rh_chunks(built_index, embedder):
    index, _ = built_index
    hits = retrieve(CONGES_Q, Role.IT, embedder=embedder, index=index, k=5)
    assert hits, "public/it chunks should still be searched"
    assert all(h.chunk.scope != Scope.RH for h in hits)


def test_rh_role_gets_rh_chunk_first(built_index, embedder):
    index, _ = built_index
    hits = retrieve(CONGES_Q, Role.RH, embedder=embedder, index=index, k=3)
    assert hits[0].chunk.doc_id == "RH-001"


def test_admin_sees_all_scopes(built_index, embedder):
    index, _ = built_index
    hits = retrieve(
        "vpn congés horaires", Role.ADMIN, embedder=embedder, index=index, k=10
    )
    assert {h.chunk.scope for h in hits} == {Scope.PUBLIC, Scope.IT, Scope.RH}


def test_empty_question_returns_nothing(built_index, embedder):
    index, _ = built_index
    assert retrieve("   ", Role.ADMIN, embedder=embedder, index=index, k=3) == []


def _llm_returning(text: str) -> PydanticAILLM:
    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[TextPart(text)])

    return PydanticAILLM.from_spec("test:fn", model=FunctionModel(respond))


async def test_answer_with_valid_citation(built_index, embedder):
    index, _ = built_index
    llm = _llm_returning("22 jours ouvrables [RH-001 | section Congés annuels].")
    ans = await answer_question(
        CONGES_Q,
        Role.RH,
        embedder=embedder,
        index=index,
        llm=llm,
        top_k=3,
        min_score=0.0,
    )
    assert not ans.abstained
    assert [c.doc_id for c in ans.citations] == ["RH-001"]
    assert ans.citations[0].page_or_section == "section Congés annuels"
    assert (
        ans.index_version == "vtest" and ans.latency_ms >= 0 and len(ans.trace_id) == 12
    )


async def test_abstention_when_model_says_so(built_index, embedder):
    index, _ = built_index
    llm = _llm_returning(ABSTAIN_TOKEN)
    ans = await answer_question(
        "quel est le prix du bitcoin ?",
        Role.IT,
        embedder=embedder,
        index=index,
        llm=llm,
        top_k=3,
        min_score=0.0,
    )
    assert ans.abstained and ans.citations == [] and "reformuler" in ans.answer


async def test_abstention_when_no_evidence_above_min_score(built_index, embedder):
    index, _ = built_index
    llm = _llm_returning("should never be called")
    ans = await answer_question(
        "zzzz qqqq",
        Role.IT,
        embedder=embedder,
        index=index,
        llm=llm,
        top_k=3,
        min_score=0.99,
    )
    assert ans.abstained and ans.answer != "should never be called"


async def test_hallucinated_citation_is_dropped_and_leads_to_abstention(
    built_index, embedder
):
    index, _ = built_index
    llm = _llm_returning("Réponse inventée [RH-042 | page 9].")
    ans = await answer_question(
        CONGES_Q,
        Role.RH,
        embedder=embedder,
        index=index,
        llm=llm,
        top_k=3,
        min_score=0.0,
    )
    assert ans.abstained


def test_parse_citations_rejects_invented_section(built_index, embedder):
    index, _ = built_index
    hits = retrieve(CONGES_Q, Role.RH, embedder=embedder, index=index, k=3)
    _text, cites = parse_citations("x [RH-001 | inconnue] y [RH-001 | inconnue]", hits)
    assert cites == []


async def test_invented_section_leads_to_abstention(built_index, embedder):
    index, _ = built_index
    ans = await answer_question(
        CONGES_Q,
        Role.RH,
        embedder=embedder,
        index=index,
        llm=_llm_returning("22 jours [RH-001 | page 999]."),
        top_k=3,
        min_score=0.0,
    )
    assert ans.abstained and ans.citations == []


def test_parse_citations_accepts_dotted_ids_and_deduplicates(built_index, embedder):
    index, _ = built_index
    hit = retrieve(CONGES_Q, Role.RH, embedder=embedder, index=index, k=1)[0]
    hit.chunk.doc_id = "RH-conges.v2"
    tag = f"[{hit.chunk.doc_id} | {hit.chunk.page_or_section}]"
    _, cites = parse_citations(f"22 jours {tag} {tag}", [hit])
    assert len(cites) == 1 and cites[0].doc_id == "RH-conges.v2"


def test_build_model_dispatches_on_provider_prefix():
    from pydantic_ai.models.test import TestModel

    assert isinstance(build_model("test:hello"), TestModel)
    with pytest.raises(ValueError):
        build_model("unknown:model")
