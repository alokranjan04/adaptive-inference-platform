"""MockArm behaviour the rest of the test suite relies on (test strategy §5)."""

from __future__ import annotations

import json

import httpx

FAST = {"X-Mock-Latency-Ms": "0", "X-Mock-Itl-Ms": "0"}
MSG = [{"role": "user", "content": "classify this ticket"}]


async def test_completion_is_openai_shaped_and_deterministic(mockarm: httpx.AsyncClient) -> None:
    body = {"model": "mock-slm", "messages": MSG}
    a = (await mockarm.post("/v1/chat/completions", json=body, headers=FAST)).json()
    b = (await mockarm.post("/v1/chat/completions", json=body, headers=FAST)).json()
    assert a["object"] == "chat.completion"
    assert a["choices"][0]["message"]["role"] == "assistant"
    assert a["choices"][0]["message"]["content"] == b["choices"][0]["message"]["content"]
    assert a["usage"]["total_tokens"] == a["usage"]["prompt_tokens"] + a["usage"]["completion_tokens"]


async def test_max_tokens_truncates_with_length_finish(mockarm: httpx.AsyncClient) -> None:
    r = await mockarm.post(
        "/v1/chat/completions", json={"model": "mock-frontier", "messages": MSG, "max_tokens": 5}, headers=FAST
    )
    data = r.json()
    assert data["usage"]["completion_tokens"] == 5
    assert data["choices"][0]["finish_reason"] == "length"


async def test_failure_injection(mockarm: httpx.AsyncClient) -> None:
    r = await mockarm.post(
        "/v1/chat/completions", json={"model": "mock-slm", "messages": MSG}, headers={"X-Mock-Fail-Status": "503"}
    )
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "mock_injected_failure"


async def test_unknown_model_is_404(mockarm: httpx.AsyncClient) -> None:
    r = await mockarm.post("/v1/chat/completions", json={"model": "nope", "messages": MSG})
    assert r.status_code == 404


async def test_stream_emits_chunks_usage_and_done(mockarm: httpx.AsyncClient) -> None:
    body = {"model": "mock-slm", "messages": MSG, "stream": True, "stream_options": {"include_usage": True}}
    r = await mockarm.post("/v1/chat/completions", json=body, headers={**FAST, "X-Mock-Output-Tokens": "4"})
    lines = [ln[6:] for ln in r.text.split("\n\n") if ln.startswith("data: ")]
    assert lines[-1] == "[DONE]"
    chunks = [json.loads(x) for x in lines[:-1]]
    text = "".join(c["choices"][0]["delta"].get("content", "") for c in chunks if c["choices"])
    assert len(text.split()) == 4
    assert chunks[-1]["usage"]["completion_tokens"] == 4


async def test_metrics_use_vllm_names(mockarm: httpx.AsyncClient) -> None:
    await mockarm.post("/v1/chat/completions", json={"model": "mock-slm", "messages": MSG}, headers=FAST)
    text = (await mockarm.get("/metrics")).text
    for name in (
        "vllm:num_requests_running",
        "vllm:gpu_cache_usage_perc",
        "vllm:time_to_first_token_seconds_bucket",
        "vllm:generation_tokens_total",
    ):
        assert name in text
