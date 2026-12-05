# Component Spec: Gateway

**Status:** Draft v0.1 · **Phase:** 1 · **Requirements:** FR-GW-001..018, FR-CST-001, FR-CCH-001..005/008, FR-GRD-001..005, NFR-PERF-004/005

## 1. Purpose

The single data-plane entry point. Turns an OpenAI-compatible request into the cheapest acceptable answer, safely, and records what happened.

## 2. Internal pipeline

The gateway is a FastAPI app whose request handling is an explicit, ordered pipeline of stages. Each stage is a class implementing `async def __call__(ctx: RequestContext) -> StageResult` and is unit-testable in isolation.

| # | Stage | Reads | Writes to ctx | Short-circuits with |
|---|-------|-------|---------------|---------------------|
| 1 | `Ingress` | headers, body | request_id, trace context, parsed body | 400, 413 |
| 2 | `Authenticate` | config cache (keys), Entra JWKS | principal, tenant, key scopes | 401, 403 |
| 3 | `ResolveTask` | tasks | task, workload, tier, token limits | 400 `unknown_task` (strict tenants) |
| 4 | `Budget` | Redis `budget:*`, tenant | budget state | 429 `budget_exceeded` |
| 5 | `RateLimit` | Redis `rl:*`, `cc:*` | reservation | 429 `rate_limit_exceeded` |
| 6 | `InboundGuard` | guardrail policy | redacted messages, PII map, guard results | 400 `guardrail_blocked` |
| 7 | `ExactCache` | Redis `xc:*` | cache result | 200 cached |
| 8 | `Embed` | embedder | prompt embedding | – (failure → skip semantic cache, router uses no-embedding features) |
| 9 | `SemanticCache` | Redis `idx:sc` | cache result | 200 cached |
| 10 | `Route` | router library | decision (arm order, propensity) | 503 if no eligible arm |
| 11 | `Admit` | arm capacity estimates | admission ticket | 503 `capacity_exceeded` (or queue up to 2 s for standard tier) |
| 12 | `Dispatch` | arm client, endpoint picker | upstream stream | – |
| 13 | `OutboundGuard` | guardrail policy | filtered stream, schema result | 503 `output_blocked`, cascade trigger |
| 14 | `Cascade` | decision.fallbacks | next arm | 502 `upstream_error` / 422 |
| 15 | `Respond` | – | headers, SSE framing | – |
| 16 | `Finalize` (after response) | – | usage, cost, cache writes, events, limiter reconciliation | – |

`Finalize` runs in a background task bound to the request lifecycle; it MUST complete even if the client disconnects (shielded task), and MUST NOT block the response.

## 3. Interfaces

- **Inbound:** `/v1/*` per [API spec](../04-api/api-spec.md).
- **Arm clients:** `ArmClient` protocol — `async def chat(req: UpstreamRequest) -> AsyncIterator[Chunk]`, `async def embed(...)`. Implementations: `VLLMClient` (OpenAI protocol to InferencePool via endpoint picker; sets `model` to `<base>` or LoRA adapter name), `AzureOpenAIClient`, `OpenAICompatibleClient` (generic), `MockArmClient` (tests/local; deterministic, configurable latency and failure injection).
- **Events:** Kafka producer (`aiokafka`), idempotent, `linger.ms=20`, local bounded buffer 50k events; on buffer overflow drop `request` payload text first (keep metadata) and increment `sopi_events_dropped_total`.

## 4. Key behaviours

### 4.1 Normalisation (used by exact cache and event hashing)

1. Messages → canonical JSON (sorted keys, no insignificant whitespace, Unicode NFC).
2. Strip `user`, `metadata`, `stream`, `stream_options`.
3. Include `temperature`, `top_p`, `max_tokens` (effective), `stop`, `seed`, `response_format`, `tools`, `tool_choice`, task name, prompt template version.
4. Hash with SHA-256.

### 4.2 Token estimation

Use the tokenizer of the SLM base for estimation (`tokenizers` fast tokenizer, cached); frontier usage is reconciled from upstream `usage`. Estimate error is tracked (`sopi_token_estimate_error_ratio`).

### 4.3 Rate limiting

Sliding-window counters in Redis via a single Lua script per request (atomic check-and-reserve for RPM, TPM and concurrency). Reservation = estimated prompt tokens + effective max_tokens; reconcile on finish (`INCRBY` negative delta). If Redis is unavailable: fail open for 60 s with in-process token buckets at 50% of quota, then fail closed for tenants with `budget_mode = hard` (ALR-GW-04).

### 4.4 Budgets

Month-to-date spend in Redis (micro-USD integer), reconciled hourly from `usage_daily`. Threshold notifications at 50/80/100% (written to `budget_alerts`, sent via Action Group). At 100%: `hard` → 429 `budget_exceeded`; `soft` → allow and add header `X-Sopi-Budget: exceeded`.

### 4.5 Streaming

- SSE framing compatible with OpenAI; `: ping` heartbeats every 15 s.
- Backpressure: upstream read pauses when the client socket buffer is full; idle timeout 60 s.
- Cancellation: on client disconnect, cancel upstream request (vLLM aborts the sequence on connection close; frontier client closes the stream). Record `status=cancelled`.
- TTFT measured at the first content byte written to the client; ITL from inter-chunk gaps (p50/p95 per request).

### 4.6 Cascade rules

A cascade to the next arm happens when, before any byte has been sent to the client:

| Trigger | Condition |
|---------|-----------|
| Error | Connect error, 5xx, 429 from arm |
| Timeout | No first token within tier TTFT timeout |
| Breaker | Arm breaker opens mid-request |
| Schema | `json_schema` requested and output fails validation (non-stream or buffered stream) |
| Confidence | Task has `confidence_floor` and mean token log-prob of the buffered output < floor (self-hosted arms; requires `logprobs` from vLLM) |
| Safety | Outbound guard blocks and task policy says `retry_on_block` |

Max 3 attempts per request. Every attempt produces a `usage` event; the decision event records `cascade_path`.

### 4.7 Circuit breakers

Per (arm, region), in Redis so all gateway pods share state: closed → open after ≥ 20 requests in 30 s with error rate ≥ 50% or p95 TTFT > 3× SLO; open for 30 s; half-open allows 5% probe traffic; close after 20 consecutive successes.

## 5. Configuration (env / Helm values)

| Key | Default | Notes |
|-----|---------|-------|
| `SOPI_REGION` | – | Required |
| `SOPI_PG_DSN` | – | Via workload identity token auth |
| `SOPI_REDIS_URL` | – | TLS |
| `SOPI_KAFKA_BOOTSTRAP` | – | Event Hubs Kafka endpoint |
| `SOPI_CONFIG_REFRESH_S` | 30 | |
| `SOPI_EMBEDDER_URL` | – | |
| `SOPI_EPP_URL` | – | Endpoint picker |
| `SOPI_MAX_ATTEMPTS` | 3 | |
| `SOPI_STREAM_IDLE_TIMEOUT_S` | 60 | |
| `SOPI_TRACE_SUCCESS_SAMPLE` | 0.1 | |
| `SOPI_FAIL_OPEN_LIMITER_S` | 60 | |

## 6. Failure modes

| Dependency down | Behaviour | Alert |
|-----------------|-----------|-------|
| PostgreSQL | Serve from last config snapshot (≤ 24 h old); admin changes blocked | ALR-GW-05 |
| Redis | No caches; limiter fail-open then closed (4.3); breakers in-process | ALR-GW-04 |
| Embedder | Skip semantic cache; router uses non-embedding features | ALR-GW-06 |
| Event bus | Buffer up to 50k events, then shed payload text | ALR-DAT-02 |
| Content Safety API | Local classifier fallback; if also down, `regulated` tenants fail closed (400), others flag | ALR-GRD-02 |
| All arms for a task | 502 `upstream_error` | ALR-GW-01 |

## 7. Telemetry

Metrics (see [observability](../08-operations/observability.md#4-metrics-catalog)): `sopi_requests_total`, `sopi_request_duration_seconds`, `sopi_ttft_seconds`, `sopi_itl_seconds`, `sopi_gateway_overhead_seconds`, `sopi_stage_duration_seconds{stage}`, `sopi_cache_lookups_total{tier,result}`, `sopi_cascade_total{from,to,reason}`, `sopi_ratelimit_rejections_total`, `sopi_cost_usd_total`, `sopi_tokens_total`, `sopi_breaker_state`.
Spans: one span per stage (`sopi.stage.<name>`), GenAI client span per arm attempt (`chat <model>`).

## 8. Performance targets

Gateway overhead (stages 1–11 + framing) ≤ 40 ms p95 at 2,000 RPS per region with 10 pods (excluding external guardrail API time). Memory ≤ 1 GiB per pod at 500 concurrent streams. Verified by TC-PERF-001..003.
