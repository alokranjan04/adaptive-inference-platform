"""Gateway application (phase 0 skeleton).

Implemented now: health probes, ``/v1/models``, and a pass-through ``/v1/chat/completions``
(JSON and SSE) to one arm with request IDs and the ``X-Sopi-Arm`` header (api-spec §3).

Not yet implemented (phase 1, M1.1-M1.6): API-key auth, task registry, limits, guardrails,
caches, events, cost. Until M1.1 lands the gateway binds to 127.0.0.1 only and must not be
exposed beyond the laptop (security spec §10).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from sopi_core.config import Settings, get_settings
from sopi_core.ids import new_id
from sopi_core.logging import configure, get_logger
from sopi_gateway.arms import VIRTUAL_MODELS, Arm, build_arms, resolve_arm

log = get_logger("sopi.gateway")


def error(status: int, type_: str, code: str, message: str, request_id: str, param: str | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"message": message, "type": type_, "param": param, "code": code}},
        headers={"X-Request-Id": request_id},
    )


def create_app(settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure(settings.log_level)
    arms = build_arms(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.http = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.arm_timeout_s, connect=5.0), transport=transport
        )
        yield
        await app.state.http.aclose()

    app = FastAPI(title="sopi gateway", version="0.1.0", lifespan=lifespan)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz(request: Request) -> JSONResponse:
        arm = arms[settings.default_arm]
        try:
            r = await request.app.state.http.get(f"{arm.base_url}/health", timeout=2.0)
            ok = r.status_code == 200
        except httpx.HTTPError:
            ok = False
        return JSONResponse(
            status_code=200 if ok else 503, content={"status": "ok" if ok else "degraded", "default_arm": arm.name}
        )

    @app.get("/v1/models")
    async def models() -> dict[str, Any]:
        data: list[dict[str, Any]] = [
            {"id": m, "object": "model", "created": 0, "owned_by": "sopi", "sopi": {"kind": "virtual"}}
            for m in VIRTUAL_MODELS
        ]
        data += [
            {
                "id": a.name,
                "object": "model",
                "created": 0,
                "owned_by": "sopi",
                "sopi": {
                    "kind": a.kind,
                    "max_context": a.max_context,
                    "supports_tools": a.supports_tools,
                    "supports_json_schema": a.supports_json_schema,
                },
            }
            for a in arms.values()
        ]
        return {"object": "list", "data": data}

    @app.post("/v1/chat/completions", response_model=None)
    async def chat(request: Request) -> Response:
        request_id = new_id("req")
        try:
            body = await request.json()
        except ValueError:
            return error(400, "invalid_request_error", "invalid_request", "body must be JSON", request_id)
        if not isinstance(body, dict) or not isinstance(body.get("messages"), list) or not body["messages"]:
            return error(
                400,
                "invalid_request_error",
                "invalid_request",
                "messages must be a non-empty array",
                request_id,
                "messages",
            )
        arm = resolve_arm(body.get("model"), arms, settings.default_arm)
        if arm is None:
            return error(
                404,
                "invalid_request_error",
                "model_not_found",
                f"model '{body.get('model')}' is not available",
                request_id,
                "model",
            )

        upstream = {**body, "model": arm.upstream_model}
        headers = {"X-Request-Id": request_id, "X-Sopi-Arm": arm.name}
        log.info("chat.request", request_id=request_id, arm=arm.name, stream=bool(body.get("stream")))
        if body.get("stream"):
            return await _stream(request.app.state.http, arm, upstream, headers, request_id)
        try:
            r = await request.app.state.http.post(f"{arm.base_url}/v1/chat/completions", json=upstream)
        except httpx.TimeoutException:
            return error(504, "api_error", "upstream_timeout", f"arm '{arm.name}' timed out", request_id)
        except httpx.HTTPError:
            return error(502, "api_error", "upstream_error", f"arm '{arm.name}' is unreachable", request_id)
        if r.status_code >= 500:
            return error(502, "api_error", "upstream_error", f"arm '{arm.name}' failed ({r.status_code})", request_id)
        payload = r.json()
        if isinstance(payload, dict) and "model" in payload:
            payload["model"] = arm.name
        return JSONResponse(status_code=r.status_code, content=payload, headers=headers)

    return app


async def _stream(
    client: httpx.AsyncClient, arm: Arm, upstream: dict[str, Any], headers: dict[str, str], request_id: str
) -> Response:
    req = client.build_request("POST", f"{arm.base_url}/v1/chat/completions", json=upstream)
    try:
        r = await client.send(req, stream=True)
    except httpx.TimeoutException:
        return error(504, "api_error", "upstream_timeout", f"arm '{arm.name}' timed out", request_id)
    except httpx.HTTPError:
        return error(502, "api_error", "upstream_error", f"arm '{arm.name}' is unreachable", request_id)
    if r.status_code != 200:
        await r.aread()
        await r.aclose()
        code = 502 if r.status_code >= 500 else r.status_code
        return error(code, "api_error", "upstream_error", f"arm '{arm.name}' failed ({r.status_code})", request_id)

    async def relay() -> AsyncIterator[bytes]:
        try:
            async for chunk in r.aiter_raw():
                yield chunk
        finally:
            await r.aclose()

    return StreamingResponse(relay(), media_type="text/event-stream", headers=headers)


def app_factory() -> FastAPI:
    return create_app()
