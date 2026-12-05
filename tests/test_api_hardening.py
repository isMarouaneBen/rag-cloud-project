"""Probes, security headers and login throttling (step 4 of the review)."""

import pytest
from eki.api.middleware import CONTENT_SECURITY_POLICY


def test_liveness_and_readiness(api_client):
    client = api_client()
    assert client.get("/health/live").json() == {"status": "ok"}
    ready = client.get("/health/ready")
    assert ready.status_code == 200 and ready.json() == {
        "status": "ok",
        "frontend": False,
    }


@pytest.mark.parametrize("path", ["/health", "/health/ready", "/health/live"])
def test_public_probes_disclose_no_model_or_index(api_client, path):
    text = api_client().get(path).text
    for leak in ("vtest", "test:fn", "fake:test", "dense", "chunks"):
        assert leak not in text


def test_readiness_fails_on_an_empty_snapshot(api_client, make_runtime):
    from eki.adapters.index.faiss_index import FaissIndex

    runtime = make_runtime()
    runtime.index = FaissIndex(dims=runtime.index.dims, index_version="empty")
    client = api_client(runtime=runtime)
    response = client.get("/health/ready")
    assert response.status_code == 503 and response.json()["status"] == "not_ready"
    assert client.get("/health/live").status_code == 200


@pytest.mark.parametrize("path", ["/health/live", "/nowhere"])
def test_security_headers_on_every_response(api_client, path):
    headers = api_client().get(path).headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert headers["Content-Security-Policy"] == CONTENT_SECURITY_POLICY


def test_security_headers_on_early_rejections(api_client):
    response = api_client().post("/auth/login", content=b"x" * 20_000)
    assert response.status_code == 413
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_swagger_keeps_working_when_docs_are_enabled(api_client):
    client = api_client(api_docs=True)
    response = client.get("/docs")
    assert response.status_code == 200
    assert "Content-Security-Policy" not in response.headers
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_login_is_throttled_per_username(api_client):
    client = api_client(login_rate_limit_per_minute=3)
    for _ in range(3):
        bad = client.post(
            "/auth/login", json={"username": "admin", "password": "guess"}
        )
        assert bad.status_code == 401
    blocked = client.post(
        "/auth/login", json={"username": "Admin ", "password": "admin-demo"}
    )
    assert blocked.status_code == 429 and blocked.json()["error"] == "rate_limited"
    assert int(blocked.headers["Retry-After"]) >= 1
    # Another account is not affected.
    ok = client.post("/auth/login", json={"username": "rh", "password": "rh-demo"})
    assert ok.status_code == 200
