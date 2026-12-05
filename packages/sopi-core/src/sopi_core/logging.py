"""Structured JSON logging. Prompt and response bodies are never logged (NFR-PRIV-001, TM-04)."""

from __future__ import annotations

import logging
from typing import Any

import structlog

# Field names that must never reach a log line, even by accident (log field denylist, security spec TM-04).
DENYLIST = frozenset({"messages", "prompt", "content", "input", "completion", "api_key", "authorization"})


def _drop_denied(_: Any, __: str, event: dict[str, Any]) -> dict[str, Any]:
    for key in DENYLIST.intersection(event):
        event[key] = "[dropped]"
    return event


def configure(level: str = "INFO") -> None:
    logging.basicConfig(level=level, format="%(message)s")
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _drop_denied,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level)),
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)  # type: ignore[no-any-return]
