"""Phase 0 gateway skeleton: pass-through to one arm with request IDs (prep for TC-GW-001/002/008)."""

from __future__ import annotations

import json

import httpx

MSG = [{"role": "user", "content": "hello"}]


async def test_health(gateway: httpx.AsyncClient) -> None:
    assert (await gateway.get("/healthz")).json() == {"status": "ok"}
    assert (await gateway.get("/readyz")).status_code == 200


async def test_models_lists_virtual_and_arms(gateway: httpx.AsyncClient) -> None:
    ids = {m["id"] for m in (await gateway.get("/v1/models")).json()["data"]}
    assert {"auto", "auto-fast", "auto-quality", "frontier", "slm", "mid"} <= ids


async def test_chat_auto_goes_to_default_arm_with_headers(gateway: httpx.AsyncClient) -> None:
    r = await gateway.post("/v1/chat/completions", json={"model": "auto", "messages": MSG, "max_tokens": 3})
    assert r.status_code == 200
    assert r.headers["X-Sopi-Arm"] == "frontier"
    assert r.headers["X-Request-Id"].startswith("req_") and len(r.headers["X-Request-Id"]) == 30
    data = r.json()
    assert data["model"] == "frontier"
    assert data["usage"]["completion_tokens"] == 3


async def test_chat_stream_passthrough(gateway: httpx.AsyncClient) -> None:
    body = {"model": "frontier", "messages": MSG, "stream": True, "max_tokens": 3}
    r = await gateway.post("/v1/chat/completions", json=body)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["X-Sopi-Arm"] == "frontier"
    payloads = [p[6:] for p in r.text.split("\n\n") if p.startswith("data: ")]
    assert payloads[-1] == "[DONE]"
    assert json.loads(payloads[-2])["choices"][0]["finish_reason"] == "length"


async def test_validation_errors_use_error_catalog(gateway: httpx.AsyncClient) -> None:
    r = await gateway.post("/v1/chat/completions", json={"model": "auto", "messages": []})
    assert r.status_code == 400
    err = r.json()["error"]
    assert (err["type"], err["code"], err["param"]) == ("invalid_request_error", "invalid_request", "messages")
    r = await gateway.post("/v1/chat/completions", json={"model": "gpt-9", "messages": MSG})
    assert r.status_code == 404 and r.json()["error"]["code"] == "model_not_found"


async def test_unreachable_arm_is_502_upstream_error(mockarm_app) -> None:  # type: ignore[no-untyped-def]
    from sopi_core.config import Settings
    from sopi_gateway.app import create_app

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    app = create_app(Settings(_env_file=None), transport=httpx.MockTransport(refuse))  # type: ignore[call-arg]
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw") as c:
            r = await c.post("/v1/chat/completions", json={"model": "auto", "messages": MSG})
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "upstream_error"
    assert r.headers["X-Request-Id"].startswith("req_")
