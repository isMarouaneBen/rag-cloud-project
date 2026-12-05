"""Step 5: per-answer event, per-request token usage, Application Insights wiring."""

import asyncio
import json
import logging

from eki.api.logging_config import JsonFormatter
from eki.api.telemetry import configure_telemetry
from eki.release import prompt_version

VPN_Q = "comment se connecter au VPN ?"


def _answer_records(caplog):
    return [r for r in caplog.records if r.getMessage() == "answer"]


def test_every_answer_emits_one_content_free_event(api_client, login, caplog):
    marker = "MARQUEUR-EVENT-91f2"
    client = api_client()
    token = login(client, "rh")
    with caplog.at_level(logging.INFO, logger="eki.api"):
        response = client.post(
            "/api/query",
            json={"question": f"{marker} {VPN_Q}"},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 200
    (record,) = _answer_records(caplog)
    assert record.trace_id == response.json()["trace_id"]
    assert record.role == "rh" and record.abstained is True and record.citations == 0
    assert record.llm_model == "test:fn" and record.index_version == "vtest"
    assert record.prompt_version == prompt_version()
    assert record.cost_usd == 0.0  # simulated model: free, not unknown
    assert isinstance(record.retrieval_ms, int)
    entry = json.loads(JsonFormatter().format(record))
    assert entry["msg"] == "answer" and entry["abstained"] is True
    assert marker not in caplog.text and marker not in json.dumps(entry)


def test_answer_event_prices_billed_models(make_runtime):
    from eki.api.routers.query import answer_event
    from eki.config import ModelPrice
    from eki.domain.models import Answer

    rt = make_runtime()
    rt.settings = rt.settings.model_copy(
        update={
            "llm_model": "azure:chat",
            "pricing": {"azure:chat": ModelPrice(input=1, output=2)},
        }
    )
    ans = Answer(
        answer="x", trace_id="t1", latency_ms=5, model_version="azure:chat",
        index_version="v", tokens_in=1_000_000, tokens_out=500_000,
    )  # fmt: skip
    event = answer_event(rt, ans, "it", "p")
    assert event["cost_usd"] == 2.0
    rt.settings = rt.settings.model_copy(update={"pricing": {}})
    assert (
        answer_event(rt, ans, "it", "p")["cost_usd"] is None
    )  # unknown, never a fake 0


def test_token_usage_is_per_request_under_concurrency():
    from eki.adapters.llm.pydantic_ai import PydanticAILLM
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel
    from pydantic_ai.usage import RequestUsage

    async def respond(messages, info):
        prompt = messages[-1].parts[-1].content
        await asyncio.sleep(0.01 if prompt == "slow" else 0)
        n = 100 if prompt == "slow" else 7
        return ModelResponse(parts=[TextPart("ok")], usage=RequestUsage(input_tokens=n))

    llm = PydanticAILLM.from_spec("test:fn", model=FunctionModel(respond))

    async def one(prompt):
        await llm.generate("system", prompt)
        await asyncio.sleep(0.02)  # the other request finishes meanwhile
        return llm.last_tokens_in

    async def both():
        return await asyncio.gather(one("slow"), one("fast"))

    assert asyncio.run(both()) == [100, 7]


def test_telemetry_is_off_without_a_connection_string(monkeypatch):
    called = []
    monkeypatch.setattr(
        "azure.monitor.opentelemetry.configure_azure_monitor",
        lambda **kw: called.append(kw),
    )
    assert configure_telemetry({}) is False
    assert configure_telemetry({"APPLICATIONINSIGHTS_CONNECTION_STRING": "  "}) is False
    assert called == []


def test_telemetry_exports_only_the_eki_logger_and_fastapi(monkeypatch):
    called = []
    monkeypatch.setattr(
        "azure.monitor.opentelemetry.configure_azure_monitor",
        lambda **kw: called.append(kw),
    )
    monkeypatch.delenv("OTEL_PYTHON_FASTAPI_EXCLUDED_URLS", raising=False)
    env = {"APPLICATIONINSIGHTS_CONNECTION_STRING": "InstrumentationKey=00000000-0000"}
    assert configure_telemetry(env) is True
    (kw,) = called
    assert kw["logger_name"] == "eki" and kw["credential"] is not None
    options = kw["instrumentation_options"]
    assert options["fastapi"] == {"enabled": True}
    assert all(not v["enabled"] for k, v in options.items() if k != "fastapi")
    import os

    assert os.environ["OTEL_PYTHON_FASTAPI_EXCLUDED_URLS"] == "health"
