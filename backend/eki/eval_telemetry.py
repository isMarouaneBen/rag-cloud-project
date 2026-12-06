"""Evaluation results as Application Insights events (`eki publish-eval`, run by release.yml).

Each live evaluation becomes one `eval_run` record in the `traces` table: experiment, commit,
snapshot, models, prompt fingerprint, every aggregate metric and the gate verdict. Quality then
sits next to the runtime telemetry (`answer` events) and can be charted release after release
(docs/RUNBOOK.md §3). Only aggregates leave: the per-question rows (question text, documents)
are never part of the event.

Ingestion is Entra ID only, like the API: the caller needs Monitoring Metrics Publisher on the
Application Insights resource (id-eki-ci in CI, the operator for a manual backfill).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

EVENT_NAME = "eval_run"
LOGGER_NAME = "eki.eval"
SERVICE_NAME = "eki-eval"

# Report fields copied as they are; anything else (rows, judge token pairs) stays out.
_REPORT_FIELDS = (
    "checked_at_utc",
    "tag",
    "mode",
    "experiment",
    "index_version",
    "snapshot_sha256",
    "served_model",
    "embedding_model",
    "prompt_style",
    "prompt_version",
    "judge_model",
    "judge_is_generator",
    "ragas_status",
    "questions",
)


def _scalar(value: Any) -> bool:
    return isinstance(value, (str, bool, int, float))


def eval_event(
    report: Mapping[str, Any],
    *,
    violations: Sequence[str],
    git_sha: str = "",
    source: str = "release",
) -> dict[str, Any]:
    """Flat, content-free attributes of one evaluation run (OpenTelemetry scalar values only)."""
    event: dict[str, Any] = {key: report[key] for key in _REPORT_FIELDS if _scalar(report.get(key))}
    metrics = report.get("metrics", {})
    event.update(
        {
            name: value
            for name, value in metrics.items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        }
    )
    event["source"] = source
    event["git_sha"] = git_sha
    event["gate_passed"] = not violations
    event["gate_violations"] = " ; ".join(violations)
    return event


class _RecordingExporter:
    """Keeps the export results so a failed upload is reported instead of silently dropped."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.results: list[Any] = []

    def export(self, batch: Any) -> Any:
        result = self.inner.export(batch)
        self.results.append(result)
        return result

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return True

    def shutdown(self) -> None:
        self.inner.shutdown()


def publish_event(
    event: Mapping[str, Any], connection_string: str = "", *, exporter: Any = None
) -> bool:
    """Send one `eval_run` record synchronously. Returns True when the export succeeded.

    `exporter` replaces the Azure Monitor exporter in tests (any OpenTelemetry log exporter).
    """
    from opentelemetry._logs import LogRecord, SeverityNumber
    from opentelemetry.sdk._logs import LoggerProvider
    from opentelemetry.sdk._logs.export import SimpleLogRecordProcessor
    from opentelemetry.sdk.resources import Resource

    if exporter is None:
        from azure.identity import DefaultAzureCredential
        from azure.monitor.opentelemetry.exporter import AzureMonitorLogExporter

        exporter = AzureMonitorLogExporter(
            connection_string=connection_string,
            credential=DefaultAzureCredential(),
            disable_offline_storage=True,  # a one-shot CLI: no retry cache left on disk
        )
    recording = _RecordingExporter(exporter)
    provider = LoggerProvider(resource=Resource.create({"service.name": SERVICE_NAME}))
    provider.add_log_record_processor(SimpleLogRecordProcessor(recording))
    try:
        provider.get_logger(LOGGER_NAME).emit(
            LogRecord(
                body=EVENT_NAME,  # the `message` column of the traces table
                attributes=dict(event),  # customDimensions
                severity_number=SeverityNumber.INFO,
                severity_text="INFO",
            )
        )
    finally:
        provider.shutdown()
    # The result enum was renamed across SDK versions (LogExportResult -> LogRecordExportResult).
    return bool(recording.results) and all(r.name == "SUCCESS" for r in recording.results)
