"""J4 API contract: status codes, trace ids, controlled errors. No network."""

import asyncio
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from eki.api.auth import AUDIENCE, ISSUER, create_token
from eki.runtime import RuntimeLoadError, build_runtime

from tests.conftest import TEST_JWT_SECRET

CONGES_Q = "combien de jours de congés annuels payés pour un salarié ?"
RH_CITED = "22 jours ouvrables [RH-001 | section Congés annuels]."


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_health_ok(api_client):
    client = api_client()
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok" and body["index_version"] == "vtest"
    assert set(body["chunks_per_scope"]) == {"public", "it", "rh"}
    assert body["frontend"] is False
    assert "secret" not in response.text.lower() and "\\\\" not in response.text
    assert response.headers["X-Trace-Id"]


def test_query_cited_answer_200(api_client, login):
    client = api_client(RH_CITED)
    token = login(client, "rh")
    response = client.post(
        "/api/query", json={"question": CONGES_Q}, headers=_auth(token)
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["abstained"] is False
    assert [c["doc_id"] for c in body["citations"]] == ["RH-001"]
    assert body["trace_id"] == response.headers["X-Trace-Id"]
    assert body["model_version"] == "test:fn" and body["index_version"] == "vtest"
    assert body["latency_ms"] >= 0


def test_query_abstention_200(api_client, login):
    client = api_client("[ABSTENTION]")
    token = login(client, "rh")
    response = client.post(
        "/api/query", json={"question": CONGES_Q}, headers=_auth(token)
    )
    assert response.status_code == 200
    body = response.json()
    assert body["abstained"] is True and body["citations"] == []
    assert "reformuler" in body["answer"]


def test_client_trace_id_is_honoured(api_client, login):
    client = api_client()
    token = login(client)
    headers = {**_auth(token), "X-Trace-Id": "client-trace-0001"}
    response = client.post("/api/query", json={"question": "VPN"}, headers=headers)
    assert response.status_code == 200
    assert response.json()["trace_id"] == "client-trace-0001"
    assert response.headers["X-Trace-Id"] == "client-trace-0001"


@pytest.mark.parametrize("question", ["", "   ", "\n\t"])
def test_query_blank_question_400(api_client, login, question):
    client = api_client()
    token = login(client)
    response = client.post(
        "/api/query", json={"question": question}, headers=_auth(token)
    )
    assert response.status_code == 400
    body = response.json()
    assert body["error"] == "validation_error" and body["trace_id"]


def test_query_length_limit_400(api_client, login):
    client = api_client()
    token = login(client)
    too_long = client.post(
        "/api/query", json={"question": "x" * 2001}, headers=_auth(token)
    )
    assert too_long.status_code == 400
    at_limit = client.post(
        "/api/query", json={"question": "x" * 2000}, headers=_auth(token)
    )
    assert at_limit.status_code == 200


def test_query_role_in_body_rejected_400(api_client, login):
    client = api_client(RH_CITED)
    token = login(client)
    response = client.post(
        "/api/query", json={"question": CONGES_Q, "role": "admin"}, headers=_auth(token)
    )
    assert response.status_code == 400
    assert response.json()["error"] == "validation_error"


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Token abc"},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer "},
        {"Authorization": "Bearer not.a.jwt"},
        {"Authorization": "Bearer a b"},
    ],
)
def test_query_missing_or_malformed_token_401(api_client, headers):
    client = api_client()
    response = client.post("/api/query", json={"question": "VPN"}, headers=headers)
    assert response.status_code == 401
    assert response.json()["error"] in {"missing_token", "invalid_token"}


def test_query_expired_token_401(api_client, api_env):
    client = api_client()
    from eki.domain.models import Role

    token, _ = create_token(
        "it",
        Role.IT,
        secret=api_env,
        ttl=timedelta(minutes=60),
        now=datetime.now(UTC) - timedelta(hours=2),
    )
    response = client.post("/api/query", json={"question": "VPN"}, headers=_auth(token))
    assert response.status_code == 401
    assert response.json()["error"] == "token_expired"


def test_unknown_role_claim_403(api_client, api_env):
    client = api_client()
    now = int(datetime.now(UTC).timestamp())
    token = jwt.encode(
        {
            "sub": "x",
            "role": "superuser",
            "iat": now,
            "exp": now + 600,
            "aud": AUDIENCE,
            "iss": ISSUER,
        },
        api_env,
        algorithm="HS256",
    )
    response = client.post("/api/query", json={"question": "VPN"}, headers=_auth(token))
    assert response.status_code == 403
    assert response.json()["error"] == "role_not_allowed"


def test_unknown_route_404_json(api_client):
    client = api_client()
    response = client.get("/api/nope")
    assert response.status_code == 404
    body = response.json()
    assert (
        body["error"] == "not_found"
        and body["trace_id"] == response.headers["X-Trace-Id"]
    )


def test_internal_error_500_controlled(api_client, login, monkeypatch):
    client = api_client()
    token = login(client)

    async def boom(*args, **kwargs):
        raise RuntimeError("boom-secret-detail")

    monkeypatch.setattr("eki.api.routers.query.answer", boom)
    response = client.post("/api/query", json={"question": "VPN"}, headers=_auth(token))
    assert response.status_code == 500
    body = response.json()
    assert body["error"] == "internal_error" and body["trace_id"]
    assert (
        "boom-secret-detail" not in response.text and "Traceback" not in response.text
    )
    assert response.headers["X-Trace-Id"] == body["trace_id"]


def test_timeout_504(api_client, login, monkeypatch):
    client = api_client(api_request_timeout_s=0.01)
    token = login(client)

    async def slow(*args, **kwargs):
        await asyncio.sleep(1)

    monkeypatch.setattr("eki.api.routers.query.answer", slow)
    response = client.post("/api/query", json={"question": "VPN"}, headers=_auth(token))
    assert response.status_code == 504
    assert response.json()["error"] == "timeout"


def test_body_too_large_413(api_client, login):
    client = api_client(api_max_body_bytes=64)
    token = login(client, "admin", "admin-demo")
    response = client.post(
        "/api/query", json={"question": "y" * 100}, headers=_auth(token)
    )
    assert response.status_code == 413
    assert response.json()["error"] == "payload_too_large"


def test_login_returns_role_and_expiry(api_client):
    client = api_client()
    response = client.post(
        "/auth/login", json={"username": "rh", "password": "rh-demo"}
    )
    assert response.status_code == 200
    body = response.json()
    assert (
        body["role"] == "rh"
        and body["token_type"] == "bearer"
        and body["expires_in"] == 3600
    )
    assert body["username"] == "rh" and body["access_token"].count(".") == 2


@pytest.mark.parametrize(
    "payload",
    [
        {"username": "it", "password": "wrong"},
        {"username": "nobody", "password": "it-demo"},
        {"username": "it", "password": ""},
    ],
)
def test_login_rejected_401_or_400(api_client, payload):
    client = api_client()
    response = client.post("/auth/login", json=payload)
    assert response.status_code in (400, 401)
    if response.status_code == 401:
        assert response.json()["error"] == "invalid_credentials"


def test_create_app_fails_closed_without_secret_in_prod(monkeypatch, make_runtime):
    from eki.api.app import create_app
    from eki.api.settings import ApiSettings

    monkeypatch.delenv("EKI_JWT_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="EKI_JWT_SECRET"):
        create_app(
            runtime=make_runtime(), api_settings=ApiSettings(_env_file=None, env="prod")
        )


def test_short_secret_rejected():
    from eki.api.settings import ApiSettings
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ApiSettings(_env_file=None, env="prod", jwt_secret="short")


def test_app_builds_runtime_from_saved_snapshot(built_index, tmp_path, api_env):
    from eki.api.app import create_app
    from eki.api.settings import ApiSettings
    from eki.config import Settings
    from fastapi.testclient import TestClient

    index, _ = built_index
    index_dir = tmp_path / "index"
    index.save(index_dir, extra_manifest={"embedding_model": "fake:hashed-bow"})
    settings = Settings(
        _env_file=None,
        index_dir=index_dir,
        embedding_model="fake:x",
        llm_model="test:[ABSTENTION]",
    )
    app = create_app(
        settings,
        api_settings=ApiSettings(_env_file=None, frontend_dir=tmp_path / "none"),
    )
    with TestClient(app) as client:
        assert client.get("/health").json()["index_version"] == "vtest"

    index.save(index_dir, extra_manifest={"embedding_model": "other-model"})
    with pytest.raises(RuntimeLoadError, match="differs from the snapshot"):
        build_runtime(settings)


def test_cli_serve_fails_closed_on_bad_snapshot(tmp_path, monkeypatch):
    from eki.cli import app
    from typer.testing import CliRunner

    monkeypatch.setenv("EKI_ENV", "test")
    monkeypatch.setenv("EKI_JWT_SECRET", TEST_JWT_SECRET)
    config = tmp_path / "c.yaml"
    config.write_text(
        f'index_dir: "{(tmp_path / "missing").as_posix()}"\nembedding_model: fake:test\n',
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["serve", "--config", str(config)])
    assert result.exit_code == 2 and "No index" in result.output
