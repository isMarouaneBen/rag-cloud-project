from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path

import pytest
from eki.adapters.embeddings.fake import FakeEmbedder
from eki.adapters.index.faiss_index import FaissIndex
from eki.adapters.parsers import parser_for
from eki.adapters.parsers.markdown import split_front_matter
from eki.adapters.storage.local_fs import list_sources
from eki.domain.services.ingestion import ingest

RH_DOC = """---
title: Politique de congés
doc_id: RH-001
scope: rh
---
# Congés annuels

Chaque salarié bénéficie de 22 jours ouvrables de congés annuels payés. La demande de congé
se fait via le portail RH au moins deux semaines avant le départ.

# Grille des primes

La prime de fin d'année est confidentielle et varie selon le grade. Le directeur général
perçoit une prime de 60000 dirhams.
"""

IT_DOC = """---
title: Procédure VPN
doc_id: IT-001
scope: it
---
# Connexion VPN

Pour se connecter au VPN, installer le client FortiClient puis utiliser le serveur
vpn.exemple.ma avec son identifiant Active Directory. Le code MFA est demandé à chaque connexion.
"""

PUBLIC_DOC = """---
title: Horaires et accès
doc_id: PUB-001
scope: public
---
# Horaires

Les bureaux sont ouverts du lundi au vendredi de 8h30 à 17h30. Le siège se situe à Casablanca.
"""

TEST_JWT_SECRET = "test-secret-0123456789abcdef0123456789abcdef"  # gitleaks:allow


def front_matter(path: Path) -> dict:
    if path.suffix == ".md":
        return split_front_matter(path.read_text(encoding="utf-8"))[0]
    return {}


@pytest.fixture
def corpus(tmp_path: Path) -> Path:
    for scope, name, text in [
        ("rh", "conges.md", RH_DOC),
        ("it", "vpn.md", IT_DOC),
        ("public", "horaires.md", PUBLIC_DOC),
    ]:
        (tmp_path / scope).mkdir(parents=True, exist_ok=True)
        (tmp_path / scope / name).write_text(text, encoding="utf-8")
    return tmp_path


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder(dims=64)


@pytest.fixture
def built_index(corpus: Path, embedder: FakeEmbedder) -> tuple[FaissIndex, object]:
    index = FaissIndex(dims=embedder.dims, index_version="vtest")
    report = ingest(
        list_sources(corpus),
        parser_for=parser_for,
        embedder=embedder,
        index=index,
        chunk_size=40,
        chunk_overlap=5,
        front_matter_for=front_matter,
    )
    return index, report


# ---- API fixtures (no network: fake embedder, FunctionModel LLM, injected runtime) ----------


@pytest.fixture
def api_env(monkeypatch) -> str:
    monkeypatch.setenv("EKI_ENV", "test")
    monkeypatch.setenv("EKI_JWT_SECRET", TEST_JWT_SECRET)
    for key in (
        "EKI_DEMO_PASSWORD_IT",
        "EKI_DEMO_PASSWORD_RH",
        "EKI_DEMO_PASSWORD_ADMIN",
    ):
        monkeypatch.delenv(key, raising=False)
    return TEST_JWT_SECRET


@pytest.fixture
def make_runtime(built_index, embedder) -> Callable:
    """make_runtime(llm_text, hybrid=False, index=None, **settings) -> Runtime whose LLM always
    says llm_text, over the fixture index or the given one."""
    from eki.adapters.llm.pydantic_ai import PydanticAILLM
    from eki.config import Settings
    from eki.domain.models import RetrievalOptions, Scope
    from eki.runtime import Runtime
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    def factory(
        llm_text: str = "[ABSTENTION]",
        *,
        hybrid: bool = False,
        index: FaissIndex | None = None,
        **overrides,
    ) -> Runtime:
        index = index or built_index[0]
        settings = Settings(
            _env_file=None,
            embedding_model="fake:test",
            llm_model="test:fn",
            top_k=3,
            min_score=0.0,
            retrieval=RetrievalOptions(
                mode="hybrid" if hybrid else "dense", rewrite=False, rerank=False
            ),
            **overrides,
        )

        def respond(messages, info) -> ModelResponse:
            return ModelResponse(parts=[TextPart(llm_text)])

        llm = PydanticAILLM.from_spec("test:fn", model=FunctionModel(respond))
        lexical = None
        if hybrid:
            from eki.adapters.index.bm25 import Bm25Index

            lexical = Bm25Index(index.chunks(set(Scope)), index.index_version)
        return Runtime(
            settings=settings,
            embedder=embedder,
            index=index,
            lexical=lexical,
            llm=llm,
            rewriter=None,
            reranker=None,
        )

    return factory


@pytest.fixture
def api_client(api_env, make_runtime, tmp_path) -> Callable:
    """api_client(llm_text, runtime=None, **api_settings) -> started TestClient (lifespan run)."""
    from eki.api.app import create_app
    from eki.api.settings import ApiSettings
    from fastapi.testclient import TestClient

    stack = ExitStack()

    def factory(
        llm_text: str = "[ABSTENTION]", *, runtime=None, **api_overrides
    ) -> TestClient:
        api_overrides.setdefault("frontend_dir", tmp_path / "no-frontend")
        api = ApiSettings(_env_file=None, **api_overrides)
        app = create_app(runtime=runtime or make_runtime(llm_text), api_settings=api)
        return stack.enter_context(TestClient(app, raise_server_exceptions=False))

    yield factory
    stack.close()


@pytest.fixture
def login() -> Callable:
    def do_login(client, username: str = "it", password: str | None = None) -> str:
        response = client.post(
            "/auth/login",
            json={"username": username, "password": password or f"{username}-demo"},
        )
        assert response.status_code == 200, response.text
        return response.json()["access_token"]

    return do_login
