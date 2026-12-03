"""J9: per-user rate limiting on /api/query and structured JSON logs without question text."""

import json
import logging

from eki.api.logging_config import JsonFormatter
from eki.api.rate_limit import SlidingWindowLimiter

VPN_Q = "comment se connecter au VPN ?"


def _ask(client, token: str, question: str = VPN_Q):
    return client.post(
        "/api/query",
        json={"question": question},
        headers={"Authorization": f"Bearer {token}"},
    )


def test_sliding_window_limiter_blocks_then_recovers():
    now = [0.0]
    limiter = SlidingWindowLimiter(2, window_s=60.0, clock=lambda: now[0])
    assert limiter.hit("it") is None
    assert limiter.hit("it") is None
    assert limiter.hit("it") == 60.0
    assert limiter.hit("rh") is None  # independent keys
    now[0] = 30.0
    assert limiter.hit("it") == 30.0
    now[0] = 60.0
    assert limiter.hit("it") is None


def test_limiter_zero_disables():
    limiter = SlidingWindowLimiter(0)
    assert all(limiter.hit("it") is None for _ in range(100))


def test_query_rate_limited_per_user(api_client, login):
    client = api_client(api_rate_limit_per_minute=2)
    it_token, rh_token = login(client, "it"), login(client, "rh")
    assert _ask(client, it_token).status_code == 200
    assert _ask(client, it_token).status_code == 200
    blocked = _ask(client, it_token)
    assert blocked.status_code == 429
    assert blocked.json()["error"] == "rate_limited"
    assert int(blocked.headers["Retry-After"]) >= 1
    assert blocked.headers["X-Trace-Id"] == blocked.json()["trace_id"]
    assert _ask(client, rh_token).status_code == 200  # another user is not affected


def test_unauthenticated_requests_do_not_consume_quota(api_client, login):
    client = api_client(api_rate_limit_per_minute=1)
    for _ in range(3):
        assert _ask(client, "not-a-token").status_code == 401
    assert _ask(client, login(client, "it")).status_code == 200


def test_access_log_has_trace_id_and_no_question(api_client, login, caplog):
    marker = "MARQUEUR-LOG-7c1d"
    client = api_client()
    token = login(client)
    with caplog.at_level(logging.INFO, logger="eki.api"):
        response = _ask(client, token, f"{marker} {VPN_Q}")
    records = [
        r
        for r in caplog.records
        if r.getMessage() == "request" and r.path == "/api/query"
    ]
    assert records and records[-1].status == 200
    assert records[-1].trace_id == response.headers["X-Trace-Id"]
    assert marker not in caplog.text


def test_json_formatter_emits_one_object_with_whitelisted_fields():
    record = logging.LogRecord(
        "eki.api", logging.INFO, __file__, 1, "request", None, None
    )
    record.trace_id, record.status, record.path = "abc123def456", 200, "/api/query"
    record.question = "jamais dans les logs"
    entry = json.loads(JsonFormatter().format(record))
    assert entry["msg"] == "request" and entry["level"] == "INFO"
    assert entry["trace_id"] == "abc123def456" and entry["status"] == 200
    assert "question" not in entry


def test_json_formatter_includes_exception_type():
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        import sys

        record = logging.LogRecord(
            "eki.api",
            logging.ERROR,
            __file__,
            1,
            "request failed",
            None,
            sys.exc_info(),
        )
    entry = json.loads(JsonFormatter().format(record))
    assert entry["exc_type"] == "RuntimeError" and "Traceback" in entry["exc"]
