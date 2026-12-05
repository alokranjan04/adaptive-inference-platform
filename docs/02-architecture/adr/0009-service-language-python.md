# ADR-0009: Python 3.12 + FastAPI for services

- **Status:** Proposed (confirm with owner) · **Date:** 2026-12-05

## Context
The ML ecosystem (vLLM, TRL, PEFT, MLflow, Presidio, OPE libraries) is Python. A small team benefits from one language.

## Decision
Python 3.12, FastAPI, uvicorn (uvloop), httpx, Pydantic v2, SQLAlchemy 2 + Alembic, OpenTelemetry SDK. Package management with `uv`. Lint/format `ruff`, types `mypy --strict` on core packages, tests `pytest`.

## Alternatives
Go for the gateway (lower latency/memory per stream; splits the codebase). Rust (same, higher cost).

## Consequences
− Python per-stream overhead. Mitigation: async I/O throughout, no CPU-heavy work on the event loop (PII models in a thread pool or sidecar), load tests (BM-1 gateway profile).

## Revisit when
Gateway overhead exceeds NFR-PERF-004 at target load after profiling → rewrite the hot path (proxy) in Go behind the same contract.
