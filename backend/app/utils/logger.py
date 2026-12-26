from __future__ import annotations

import logging
import sys

from pythonjsonlogger import jsonlogger


class RedactingFilter(logging.Filter):
    """Strip secret patterns from log records before they hit a sink."""

    def filter(self, record: logging.LogRecord) -> bool:
        from app.core.redact import redact_json_text, redact_obj, redact_text

        if isinstance(record.msg, str):
            record.msg = redact_json_text(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = redact_obj(record.args)
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    redact_json_text(a) if isinstance(a, str) else redact_obj(a) for a in record.args
                )
        for key, value in list(record.__dict__.items()):
            if key in {"msg", "args", "exc_info", "exc_text", "stack_info"}:
                continue
            if isinstance(value, str):
                setattr(record, key, redact_text(value))
        return True


def configure_logging(level: str = "INFO") -> None:
    """Structured JSON logging — single sink to stdout, suitable for Docker."""
    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()

    handler = logging.StreamHandler(sys.stdout)
    formatter = jsonlogger.JsonFormatter(
        "%(asctime)s %(levelname)s %(name)s %(message)s",
        rename_fields={"asctime": "ts", "levelname": "level"},
    )
    handler.setFormatter(formatter)
    handler.addFilter(RedactingFilter())
    root.addHandler(handler)

    for noisy in ("uvicorn.access", "httpx", "httpcore", "neo4j"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
