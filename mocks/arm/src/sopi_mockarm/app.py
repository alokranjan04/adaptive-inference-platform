"""MockArm server.

Serves ``/v1/chat/completions`` (JSON and SSE), ``/v1/models``, ``/health`` and ``/metrics``.
The metrics use vLLM's ``vllm:*`` names so KEDA, the endpoint picker and dashboards can be
tested against it (local profile §3).

Behaviour is deterministic for a given request so tests are repeatable. Per-request controls
(request headers win over environment defaults):

=======================  ===========================  =========================================
Header                   Env default                  Effect
=======================  ===========================  =========================================
X-Mock-Latency-Ms        MOCKARM_LATENCY_MS           added before the first token
X-Mock-Itl-Ms            MOCKARM_ITL_MS               delay between streamed chunks
X-Mock-Fail-Status       (none)                       respond with this HTTP status
X-Mock-Fail-Rate         MOCKARM_FAIL_RATE            probability of a 503
X-Mock-Output-Tokens     (profile)                    completion length in tokens
=======================  ===========================  =========================================
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import random
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, Histogram, generate_latest


@dataclass(frozen=True)
class Profile:
    model: str
    ttft_ms: int
    itl_ms: int
    output_tokens: int
    max_context: int


PROFILES: dict[str, Profile] = {
    p.model: p
    for p in (
        Profile("mock-frontier", ttft_ms=350, itl_ms=15, output_tokens=64, max_context=128_000),
        Profile("mock-mid", ttft_ms=200, itl_ms=25, output_tokens=48, max_context=32_768),
        Profile("mock-slm", ttft_ms=60, itl_ms=8, output_tokens=32, max_context=8_192),
    )
}
DEFAULT_MODEL = "mock-frontier"

_WORDS = (
    "the platform routes each request to the cheapest arm that meets the quality bar while "
    "caches absorb repeats and the learning loop distils frontier answers into small adapters"
).split()


def _env_int(name: str, default: int | None) -> int | None:
    raw = os.getenv(name)
    return int(raw) if raw not in (None, "") else default


def _header_num(request: Request, name: str, cast: type, default: Any) -> Any:
    raw = request.headers.get(name)
    return cast(raw) if raw not in (None, "") else default


def count_tokens(text: str) -> int:
    """Rough whitespace token count; MockArm only needs stable, plausible numbers."""
    return max(1, len(text.split()))


def completion_text(messages: list[dict[str, Any]], n_tokens: int) -> str:
    """Deterministic text derived from the prompt hash."""
    digest = hashlib.sha256(json.dumps(messages, sort_keys=True).encode()).digest()
    rng = random.Random(digest)
    return " ".join(rng.choice(_WORDS) for _ in range(n_tokens))


def create_app() -> FastAPI:
    app = FastAPI(title="sopi MockArm", version="0.1.0")
    registry = CollectorRegistry()
    running = Gauge("vllm:num_requests_running", "Requests in flight", ["model_name"], registry=registry)
    waiting = Gauge("vllm:num_requests_waiting", "Requests queued", ["model_name"], registry=registry)
    kv_usage = Gauge("vllm:gpu_cache_usage_perc", "Simulated KV cache usage (0-1)", ["model_name"], registry=registry)
    prompt_tokens = Counter("vllm:prompt_tokens", "Prompt tokens processed", ["model_name"], registry=registry)
    gen_tokens = Counter("vllm:generation_tokens", "Generation tokens produced", ["model_name"], registry=registry)
    ttft = Histogram(
        "vllm:time_to_first_token_seconds",
        "Time to first token",
        ["model_name"],
        registry=registry,
        buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
    )
    for p in PROFILES:
        running.labels(p).set(0)
        waiting.labels(p).set(0)
        kv_usage.labels(p).set(0)
    in_flight: dict[str, int] = {p: 0 for p in PROFILES}

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics")
    async def metrics() -> Response:
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    @app.get("/v1/models")
    async def models() -> dict[str, Any]:
        return {
            "object": "list",
            "data": [
                {
                    "id": p.model,
                    "object": "model",
                    "created": 0,
                    "owned_by": "sopi-mockarm",
                    "max_model_len": p.max_context,
                }
                for p in PROFILES.values()
            ],
        }

    @app.post("/v1/chat/completions", response_model=None)
    async def chat(request: Request) -> Response:
        body = await request.json()
        model = body.get("model") or DEFAULT_MODEL
        if model not in PROFILES:
            return _error(404, "model_not_found", f"model '{model}' is not served by MockArm")
        messages = body.get("messages")
        if not isinstance(messages, list) or not messages:
            return _error(400, "invalid_request", "messages must be a non-empty array")
        prof = PROFILES[model]

        fail_status = _header_num(request, "X-Mock-Fail-Status", int, None)
        if fail_status:
            return _error(fail_status, "mock_injected_failure", "failure injected by X-Mock-Fail-Status")
        fail_rate = _header_num(request, "X-Mock-Fail-Rate", float, float(os.getenv("MOCKARM_FAIL_RATE", "0")))
        if fail_rate and random.random() < fail_rate:
            return _error(503, "mock_injected_failure", "failure injected by fail rate")

        latency_ms = _header_num(request, "X-Mock-Latency-Ms", int, _env_int("MOCKARM_LATENCY_MS", prof.ttft_ms))
        itl_ms = _header_num(request, "X-Mock-Itl-Ms", int, _env_int("MOCKARM_ITL_MS", prof.itl_ms))
        n_out = _header_num(request, "X-Mock-Output-Tokens", int, prof.output_tokens)
        max_tokens = body.get("max_completion_tokens") or body.get("max_tokens")
        finish = "stop"
        if max_tokens is not None and int(max_tokens) < n_out:
            n_out, finish = int(max_tokens), "length"

        n_in = sum(count_tokens(str(m.get("content", ""))) for m in messages)
        text = completion_text(messages, n_out)
        created = int(time.time())
        cid = "chatcmpl-mock-" + hashlib.sha256(f"{created}{random.random()}".encode()).hexdigest()[:16]
        usage = {"prompt_tokens": n_in, "completion_tokens": n_out, "total_tokens": n_in + n_out}

        async def begin() -> float:
            in_flight[model] += 1
            running.labels(model).set(in_flight[model])
            kv_usage.labels(model).set(min(1.0, in_flight[model] / 16))
            start = time.perf_counter()
            await asyncio.sleep(latency_ms / 1000)
            ttft.labels(model).observe(time.perf_counter() - start)
            return start

        def end() -> None:
            in_flight[model] -= 1
            running.labels(model).set(in_flight[model])
            kv_usage.labels(model).set(min(1.0, in_flight[model] / 16))
            prompt_tokens.labels(model).inc(n_in)
            gen_tokens.labels(model).inc(n_out)

        if body.get("stream"):
            include_usage = bool((body.get("stream_options") or {}).get("include_usage"))

            async def events() -> AsyncIterator[bytes]:
                await begin()
                try:
                    base = {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model}
                    first = {
                        **base,
                        "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}],
                    }
                    yield _sse(first)
                    words = text.split(" ")
                    for i, w in enumerate(words):
                        piece = w if i == 0 else " " + w
                        yield _sse(
                            {**base, "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}]}
                        )
                        if itl_ms:
                            await asyncio.sleep(itl_ms / 1000)
                    yield _sse({**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]})
                    if include_usage:
                        yield _sse({**base, "choices": [], "usage": usage})
                    yield b"data: [DONE]\n\n"
                finally:
                    end()

            return StreamingResponse(events(), media_type="text/event-stream")

        await begin()
        try:
            if itl_ms:
                await asyncio.sleep(itl_ms * n_out / 1000)
        finally:
            end()
        return JSONResponse(
            {
                "id": cid,
                "object": "chat.completion",
                "created": created,
                "model": model,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": finish}],
                "usage": usage,
            }
        )

    return app


def _sse(obj: dict[str, Any]) -> bytes:
    return b"data: " + json.dumps(obj, separators=(",", ":")).encode() + b"\n\n"


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"type": "mock_error", "code": code, "message": message}})


app = create_app()
