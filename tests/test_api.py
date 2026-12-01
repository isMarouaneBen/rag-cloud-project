import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
import pytest
from eki.adapters.llm.pydantic_ai import PydanticAILLM
from eki.api.app import create_app
from eki.api.auth import AUDIENCE, ISSUER, create_token
from eki.api.settings import ApiSettings
from eki.config import Settings
from eki.domain.models import Role
from eki.runtime import Runtime
from fastapi.testclient import TestClient
from pydantic import SecretStr
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

RH_QUESTION = "combien de jours de congés annuels payés pour un salarié ?"
RH_CITATION = "22 jours ouvrables [RH-001 | section Congés annuels]."


def _llm_returning(text: str) -> PydanticAILLM:
    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[TextPart(text)])

    return PydanticAILLM.from_spec("test:api", model=FunctionModel(respond))


class _SlowLLM:
    model_version = "test:slow"
    last_tokens_in = 0
    last_tokens_out = 0

    async def generate(self, system: str, user: str) -> str:
        await asyncio.sleep(0.5)
        return RH_CITATION


class _ExplodingEmbedder:
    dims = 64
    model_name = "fake:explode"

    def embed(self, texts):
        raise RuntimeError("embedding backend unavailable")


def _runtime(built_index, embedder, llm, *, min_score: float = 0.0) -> Runtime:
    index, _ = built_index
    return Runtime(
        settings=Settings(min_score=min_score, top_k=3, index_dir=Path("unused")),
        embedder=embedder,
        index=index,
        llm=llm,
    )


@pytest.fixture
def api(built_index, embedder, tmp_path):
    app = create_app(
        runtime=_runtime(built_index, embedder, _llm_returning(RH_CITATION)),
        api_settings=ApiSettings(
            env="test",
            frontend_dir=tmp_path / "no-frontend",
            api_max_body_bytes=256,
            api_request_timeout_s=5,
        ),
    )
    with TestClient(app) as client:
        yield client, app


def _login(client: TestClient, username: str = "it", password: str = "it-demo") -> str:
    response = client.post(
        "/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_production_docs_describe_bearer_token(built_index, embedder):
    app = create_app(
        runtime=_runtime(built_index, embedder, _llm_returning(RH_CITATION)),
        api_settings=ApiSettings(env="prod", jwt_secret=SecretStr("x" * 32)),
    )
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 200
        schema = client.get("/openapi.json").json()
    assert schema["components"]["securitySchemes"]["DemoToken"]["scheme"] == "bearer"
    assert schema["paths"]["/api/query"]["post"]["security"] == [{"DemoToken": []}]
    assert "security" not in schema["paths"]["/auth/login"]["post"]


def test_health_exposes_index_contract(api):
    client, _ = api
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["index_version"] == "vtest"
    assert body["chunks_per_scope"]["rh"] > 0
    assert body["frontend"] is False


def test_login_returns_role_from_server(api):
    client, _ = api
    response = client.post(
        "/auth/login", json={"username": "rh", "password": "rh-demo"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "rh"
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0


@pytest.mark.parametrize(
    "payload",
    [
        {"username": "it", "password": "wrong"},
        {"username": "nobody", "password": "it-demo"},
        {"username": "it", "password": "it-demo", "role": "admin"},
    ],
)
def test_login_rejects_bad_input(api, payload):
    client, _ = api
    response = client.post("/auth/login", json=payload)
    assert response.status_code in (400, 401)


def test_demo_accounts_disabled_in_prod(built_index, embedder, tmp_path):
    app = create_app(
        runtime=_runtime(built_index, embedder, _llm_returning(RH_CITATION)),
        api_settings=ApiSettings(env="prod", jwt_secret=SecretStr("x" * 64)),
    )
    with TestClient(app) as client:
        response = client.post(
            "/auth/login", json={"username": "it", "password": "it-demo"}
        )
        assert response.status_code == 401


def test_query_requires_a_token(api):
    client, _ = api
    assert client.post("/api/query", json={"question": "VPN ?"}).status_code == 401
    assert (
        client.post(
            "/api/query", json={"question": "VPN ?"}, headers=_auth("not-a-jwt")
        ).status_code
        == 401
    )


def test_expired_and_invalid_role_tokens_are_rejected(api):
    client, app = api
    secret = app.state.jwt_secret
    expired, _ = create_token(
        "it",
        Role.IT,
        secret=secret,
        ttl=timedelta(hours=1),
        now=datetime.now(UTC) - timedelta(hours=2),
    )
    assert (
        client.post(
            "/api/query", json={"question": "VPN ?"}, headers=_auth(expired)
        ).status_code
        == 401
    )

    forged = jwt.encode(
        {
            "sub": "it",
            "role": "root",
            "iat": int(datetime.now(UTC).timestamp()),
            "exp": int((datetime.now(UTC) + timedelta(hours=1)).timestamp()),
            "aud": AUDIENCE,
            "iss": ISSUER,
        },
        secret,
        algorithm="HS256",
    )
    assert (
        client.post(
            "/api/query", json={"question": "VPN ?"}, headers=_auth(forged)
        ).status_code
        == 403
    )


def test_query_body_cannot_carry_a_role(api):
    client, _ = api
    token = _login(client)
    response = client.post(
        "/api/query",
        json={"question": "VPN ?", "role": "admin"},
        headers=_auth(token),
    )
    assert response.status_code == 400


def test_query_rejects_blank_and_oversized_questions(api):
    client, _ = api
    token = _login(client)
    assert (
        client.post(
            "/api/query", json={"question": "   "}, headers=_auth(token)
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/query", json={"question": "x" * 300}, headers=_auth(token)
        ).status_code
        == 413
    )


def test_it_cannot_reach_rh_documents(api):
    client, _ = api
    response = client.post(
        "/api/query", json={"question": RH_QUESTION}, headers=_auth(_login(client))
    )
    assert response.status_code == 200
    body = response.json()
    assert body["abstained"] is True
    assert all(not doc_id.startswith("RH-") for doc_id in body["retrieved_doc_ids"])


def test_rh_gets_a_cited_answer(api):
    client, _ = api
    token = _login(client, "rh", "rh-demo")
    response = client.post(
        "/api/query", json={"question": RH_QUESTION}, headers=_auth(token)
    )
    assert response.status_code == 200
    body = response.json()
    assert body["abstained"] is False
    assert [c["doc_id"] for c in body["citations"]] == ["RH-001"]
    assert body["trace_id"]


def test_timeout_is_a_controlled_504(built_index, embedder, tmp_path):
    app = create_app(
        runtime=_runtime(built_index, embedder, _SlowLLM()),
        api_settings=ApiSettings(
            env="test",
            frontend_dir=tmp_path / "no-frontend",
            api_request_timeout_s=0.01,
        ),
    )
    with TestClient(app) as client:
        response = client.post(
            "/api/query", json={"question": RH_QUESTION}, headers=_auth(_login(client))
        )
    assert response.status_code == 504
    assert response.json()["error"] == "timeout"


def test_unexpected_failure_is_a_controlled_500(built_index, tmp_path):
    app = create_app(
        runtime=_runtime(
            built_index, _ExplodingEmbedder(), _llm_returning(RH_CITATION)
        ),
        api_settings=ApiSettings(env="test", frontend_dir=tmp_path / "no-frontend"),
    )
    with TestClient(app) as client:
        response = client.post(
            "/api/query", json={"question": RH_QUESTION}, headers=_auth(_login(client))
        )
    assert response.status_code == 500
    assert response.json()["error"] == "internal_error"
    assert response.headers["X-Trace-Id"] == response.json()["trace_id"]


def test_cors_preflight_for_static_frontend(built_index, embedder, tmp_path):
    app = create_app(
        runtime=_runtime(built_index, embedder, _llm_returning(RH_CITATION)),
        api_settings=ApiSettings(
            env="test",
            frontend_dir=tmp_path / "no-frontend",
            cors_origins="https://static.example",
        ),
    )
    with TestClient(app) as client:
        response = client.options(
            "/api/query",
            headers={
                "Origin": "https://static.example",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://static.example"
