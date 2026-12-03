"""Structured JSON logs (one object per line) for `eki serve`; text stays available for dev.

Only the fields listed in _EXTRA_FIELDS are copied from `extra=`: the question text is never
logged, so it cannot leak through a log record by accident.
"""

import json
import logging
from datetime import UTC, datetime

_EXTRA_FIELDS = ("trace_id", "method", "path", "status", "duration_ms", "user", "role")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for field in _EXTRA_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                entry[field] = value
        if record.exc_info:
            entry["exc_type"] = record.exc_info[0].__name__ if record.exc_info[0] else None
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)


def configure_logging(fmt: str = "json", level: int = logging.INFO) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(
        JsonFormatter()
        if fmt == "json"
        else logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    logger = logging.getLogger("eki")
    logger.handlers[:] = [handler]
    logger.setLevel(level)
    logger.propagate = False  # one line per record, even if uvicorn configures the root
