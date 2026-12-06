"""eval_run events: aggregates and gate verdict to Application Insights, never question text."""

import json

from eki.cli import app
from eki.eval_telemetry import EVENT_NAME, eval_event, publish_event
from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter
from typer.testing import CliRunner

QUESTION = "MARQUEUR-QUESTION-7c1d comment poser un congé ?"


def _report(**metrics):
    return {
        "checked_at_utc": "2026-12-05T23:36:30+00:00",
        "tag": "release",
        "experiment": "production",
        "index_version": "v20261130-143949",
        "snapshot_sha256": None,
        "served_model": "gpt-4.1-mini-2025-04-14",
        "prompt_version": "79cb5657fe88",
        "judge_is_generator": True,
        "judge_tokens": [100, 10],
        "questions": 38,
        "metrics": {
            "faithfulness": 0.99,
            "acl_leaks": 0,
            "answer_rate": 0.95,
            **metrics,
        },
        "rows": [{"id": "G01", "question": QUESTION, "cited_doc_ids": ["RH-001"]}],
    }


def test_event_keeps_aggregates_and_drops_rows():
    event = eval_event(_report(), violations=[], git_sha="abc123")
    assert event["experiment"] == "production" and event["faithfulness"] == 0.99
    assert event["acl_leaks"] == 0 and event["questions"] == 38
    assert event["gate_passed"] is True and event["gate_violations"] == ""
    assert event["git_sha"] == "abc123" and event["source"] == "release"
    assert "rows" not in event and "judge_tokens" not in event
    assert (
        "snapshot_sha256" not in event
    )  # None is not an OpenTelemetry attribute value
    assert QUESTION not in json.dumps(event)


def test_event_records_a_red_gate():
    event = eval_event(_report(acl_leaks=1), violations=["acl_leaks 1 > 0"])
    assert (
        event["gate_passed"] is False and event["gate_violations"] == "acl_leaks 1 > 0"
    )


def test_publish_sends_one_content_free_record():
    exporter = InMemoryLogRecordExporter()
    assert publish_event(eval_event(_report(), violations=[]), exporter=exporter)
    (log,) = exporter.get_finished_logs()
    record = getattr(log, "log_record", log)
    assert record.body == EVENT_NAME
    attributes = dict(record.attributes)
    assert (
        attributes["experiment"] == "production" and attributes["faithfulness"] == 0.99
    )
    assert attributes["gate_passed"] is True
    assert QUESTION not in json.dumps({k: str(v) for k, v in attributes.items()})


def test_publish_reports_a_failed_export():
    from opentelemetry.sdk._logs.export import LogRecordExportResult

    class Failing(InMemoryLogRecordExporter):
        def export(self, batch):
            return LogRecordExportResult.FAILURE

    assert not publish_event(eval_event(_report(), violations=[]), exporter=Failing())


def test_cli_does_nothing_without_a_connection_string(tmp_path, monkeypatch):
    monkeypatch.delenv("APPLICATIONINSIGHTS_CONNECTION_STRING", raising=False)
    report = tmp_path / "report_release.json"
    report.write_text(json.dumps(_report()), encoding="utf-8")
    result = CliRunner().invoke(app, ["publish-eval", str(report)])
    assert result.exit_code == 0 and "nothing published" in result.output


def test_cli_publishes_with_the_gate_verdict(tmp_path, monkeypatch):
    from eki import eval_telemetry

    sent = {}

    def fake_publish(event, connection_string, *, exporter=None):
        sent.update(event, connection_string=connection_string)
        return True

    monkeypatch.setattr(eval_telemetry, "publish_event", fake_publish)
    monkeypatch.setenv("APPLICATIONINSIGHTS_CONNECTION_STRING", "InstrumentationKey=x")
    report = tmp_path / "report_release.json"
    report.write_text(json.dumps(_report(acl_leaks=2)), encoding="utf-8")
    gate = tmp_path / "gate.yaml"
    gate.write_text("maximums:\n  acl_leaks: 0\n", encoding="utf-8")
    result = CliRunner().invoke(
        app,
        [
            "publish-eval",
            str(report),
            "--git-sha",
            "abcdef1234567890",
            "--gate-config",
            str(gate),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "gate red (1 violation(s))" in result.output
    assert sent["gate_passed"] is False and sent["git_sha"] == "abcdef1234567890"
    assert sent["connection_string"] == "InstrumentationKey=x"
