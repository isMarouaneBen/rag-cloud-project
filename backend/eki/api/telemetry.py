"""Application Insights export (OpenTelemetry), on only with APPLICATIONINSIGHTS_CONNECTION_STRING.

What leaves the process: HTTP request telemetry (route, status, duration; never bodies or headers)
and the records of the `eki` logger, which carry only whitelisted operational fields (the
question text is never logged, see logging_config.py). Ingestion uses Entra ID (the API managed
identity holds Monitoring Metrics Publisher), so the connection string alone cannot write data.
"""

import os
from collections.abc import Mapping

CONNECTION_STRING_ENV = "APPLICATIONINSIGHTS_CONNECTION_STRING"
SERVICE_NAME = "eki-api"
# Only FastAPI is instrumented: no outgoing-call or database spans, nothing else to leak.
_INSTRUMENTATIONS = ("django", "flask", "psycopg2", "requests", "urllib", "urllib3")


def configure_telemetry(env: Mapping[str, str] | None = None) -> bool:
    """Wire the `eki` logger and FastAPI to Application Insights. Returns False when disabled.

    Call it after configure_logging (which resets the logger's handlers) and before create_app
    (FastAPI instrumentation applies to applications created afterwards).
    """
    env = os.environ if env is None else env
    connection_string = env.get(CONNECTION_STRING_ENV, "").strip()
    if not connection_string:
        return False
    from azure.identity import DefaultAzureCredential
    from azure.monitor.opentelemetry import configure_azure_monitor
    from opentelemetry.sdk.resources import Resource

    # Probes run every few seconds: keep them out of the request telemetry.
    os.environ.setdefault("OTEL_PYTHON_FASTAPI_EXCLUDED_URLS", "health")
    configure_azure_monitor(
        connection_string=connection_string,
        credential=DefaultAzureCredential(),
        logger_name="eki",
        resource=Resource.create({"service.name": SERVICE_NAME}),
        enable_live_metrics=False,
        disable_azure_core_tracing=True,
        instrumentation_options={
            "fastapi": {"enabled": True},
            **{name: {"enabled": False} for name in _INSTRUMENTATIONS},
        },
    )
    return True
