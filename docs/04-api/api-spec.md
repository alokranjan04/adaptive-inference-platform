# API Specification

| Field | Value |
|-------|-------|
| Status | Draft v0.1 |
| Owner | Platform Eng Lead |
| Contract | [openapi.yaml](openapi.yaml) (OpenAPI 3.1) is normative for shapes; this document is normative for behaviour |
| Last updated | 2026-12-05 |

## 1. Principles

1. **OpenAI wire compatibility first.** Requests and responses on `/v1/*` match the OpenAI API so unmodified OpenAI SDKs work (NFR-CMP-001). Extensions use the `metadata` object, `X-Sopi-*` headers, or fields OpenAI clients ignore.
2. **No silent behaviour changes.** Anything the platform changes (model choice, cache use, token caps) is reported in response headers.
3. **Stable errors.** OpenAI error envelope plus a stable `code` from the [error catalog](#7-error-catalog).
4. **Versioning.** `/v1` is stable; additive changes only. Admin API is `/admin/v1`.

## 2. Base URLs and environments

| Env | Data plane | Admin |
|-----|------------|-------|
| local | `http://127.0.0.1:18080/v1` | `http://127.0.0.1:18081/admin/v1` |
| dev | `https://dev.api.sopi.<domain>/v1` | `https://dev.admin.sopi.<domain>/admin/v1` (private) |
| prod | `https://api.sopi.<domain>/v1` | private endpoint only |

## 3. Authentication and authorisation

| Caller | Mechanism | Header |
|--------|-----------|--------|
| Tenant application | API key `sk-sopi-<12-char prefix><32-byte secret, base62>` | `Authorization: Bearer sk-sopi-…` |
| Service (workload identity) | Entra ID access token, audience `api://sopi` | `Authorization: Bearer <JWT>` with `tid`, `oid`, app role `Tenant.<slug>.Inference` |
| Admin user | Entra ID token, app roles below | `Authorization: Bearer <JWT>` |

Key scopes: `inference`, `batch`, `feedback`, `admin:read`, `admin:write`.

Admin roles (Entra app roles): `Platform.Admin`, `Platform.Operator`, `Tenant.Admin` (scoped to own tenant), `Tenant.Viewer`, `ML.Engineer`, `Risk.Approver`, `FinOps.Viewer`. Permission matrix: [Security §5.2](../09-security/security-privacy.md#52-authorisation-matrix).

## 4. Data-plane endpoints

### 4.1 `POST /v1/chat/completions`

Request: OpenAI Chat Completions body. Behavioural notes:

| Field | Behaviour |
|-------|-----------|
| `model` | `auto` (router, tenant λ), `auto-fast` (router with latency weight ×3), `auto-quality` (router restricted to arms with quality ≥ frontier − 0.5 pt on the task), or a concrete arm id from `GET /v1/models` (bypasses router; still subject to pins). Unknown → 404 `model_not_found`. |
| `messages` | Required. Max total size 1 MiB; max estimated tokens = arm `max_context` − `max_tokens`. |
| `max_tokens` / `max_completion_tokens` | If absent → task `default_max_tokens`. If above task `max_max_tokens` → clamped and `X-Sopi-Max-Tokens-Clamped: true` header. |
| `temperature`, `top_p`, `stop`, `seed`, `n` | Passed through. `n > 1` disables cache and is billed per choice. |
| `stream`, `stream_options.include_usage` | SSE; final chunk carries `usage` when requested. Heartbeat comment `: ping` every 15 s. |
| `response_format` | `text`, `json_object`, `json_schema`. With `json_schema` + `strict: true`, self-hosted arms use guided decoding; responses failing validation cascade (FR-GRD-005). |
| `tools`, `tool_choice` | Passed through to arms that support tools; router excludes arms without tool support. |
| `metadata` (object, string values) | Extensions (below). |
| `user` | Passed to frontier providers as a hashed value only. |

`metadata` extension keys:

| Key | Values | Purpose |
|-----|--------|---------|
| `task` | task name | Task tag (FR-GW-005); header `X-Sopi-Task` is equivalent and wins if both are set |
| `session_id` | ≤ 128 chars | Session affinity and implicit-feedback detection |
| `subject_id` | ≤ 128 chars | Data-subject key for deletion requests; hashed on arrival |
| `cache` | `default`, `bypass`, `refresh` | `refresh` skips lookup but writes |
| `trace` | `full` | Force trace sampling for this request (rate-limited per tenant) |

Response headers (all responses, including errors where known):

| Header | Example |
|--------|---------|
| `X-Request-Id` | `req_01JEXAMPLE…` |
| `traceparent` | W3C |
| `X-Sopi-Arm` | `slm` |
| `X-Sopi-Model-Version` | `slm-base@1.3.0+adapter/acme/extraction@7` |
| `X-Sopi-Cache` | `hit-exact` / `hit-semantic` / `miss` / `bypass` / `ineligible` |
| `X-Sopi-Cascade` | `slm>mid` (present only on escalation) |
| `X-Sopi-Cost-Usd` | `0.000412` (online estimate) |
| `X-RateLimit-Limit-Requests`, `X-RateLimit-Remaining-Requests`, `X-RateLimit-Limit-Tokens`, `X-RateLimit-Remaining-Tokens`, `X-RateLimit-Reset-Requests` | OpenAI-compatible names |

For streams, routing headers are sent with the initial response; `X-Sopi-Cost-Usd` and cascade info are also included in the final SSE chunk under `sopi` (ignored by OpenAI SDKs):

```
data: {"id":"chatcmpl-…","object":"chat.completion.chunk","choices":[],"usage":{…},"sopi":{"arm":"slm","cost_usd":"0.000412","cache":"miss"}}
data: [DONE]
```

Cascade during streaming: the gateway buffers the first `N` tokens (default 0 for interactive tasks: no cascade after first byte; up to the full response for `extraction`/`classification` tasks with `cascade_enabled`). Once a byte is sent to the client, the gateway never switches arms; failures after first byte terminate the stream with an `error` event.

### 4.2 `POST /v1/embeddings`

OpenAI-compatible. `model`: `auto` or embedding arm id. Batch of up to 2,048 inputs. Exact cache per input.

### 4.3 `GET /v1/models`, `GET /v1/models/{id}`

Lists virtual models (`auto`, `auto-fast`, `auto-quality`) and arms enabled for the tenant, with `owned_by: "sopi"` and extension field `sopi: {kind, max_context, supports_tools, supports_json_schema}`.

### 4.4 `POST /v1/feedback` (extension)

```json
{ "request_id": "req_01J…", "signal": "thumbs", "value": 1, "comment": "optional, redacted on arrival" }
```

- 202 Accepted with `{ "id": "fb_…" }`. Feedback for unknown or other-tenant request IDs → 404 (no existence leak).
- Accepted up to 30 days after the request. Idempotent on (`request_id`, `signal`, `Idempotency-Key`).

### 4.5 Files and batches

OpenAI-compatible: `POST /v1/files` (multipart, `purpose=batch`, ≤ 200 MB, ≤ 50,000 lines), `GET /v1/files/{id}`, `GET /v1/files/{id}/content`, `DELETE /v1/files/{id}`, `POST /v1/batches`, `GET /v1/batches/{id}`, `GET /v1/batches`, `POST /v1/batches/{id}/cancel`. Each JSONL line: `{"custom_id": "...", "method": "POST", "url": "/v1/chat/completions", "body": {...}}`. `completion_window` must be `24h`. `Idempotency-Key` supported on create.

## 5. Admin API (`/admin/v1`)

All mutating calls require `Idempotency-Key`, write an audit record and return the new `version`. Optimistic concurrency with `If-Match: <version>` (412 on mismatch).

| Method | Path | Role | Purpose |
|--------|------|------|---------|
| GET/POST | `/tenants` | Platform.Admin | List/create tenants |
| GET/PATCH/DELETE | `/tenants/{tenant_id}` | Platform.Admin; Tenant.Admin (own, limited fields) | Read/update/suspend+delete |
| GET/POST | `/tenants/{tenant_id}/keys` | Tenant.Admin | List/create keys (secret returned once) |
| DELETE | `/tenants/{tenant_id}/keys/{key_id}` | Tenant.Admin | Revoke key (effective ≤ 5 s) |
| GET/PUT | `/tenants/{tenant_id}/quotas/{tier}` | Platform.Admin | Quotas |
| GET/POST/PATCH/DELETE | `/tenants/{tenant_id}/tasks[/{task}]` | Tenant.Admin | Task registry |
| GET/PUT | `/tenants/{tenant_id}/guardrails` | Tenant.Admin (within platform bounds) | Guardrail policy |
| GET/POST/DELETE | `/routing/pins[/{pin_id}]` | Platform.Operator; Tenant.Admin (own tenant pins) | Pins |
| GET | `/routing/policies` | ML.Engineer | Policies and stages |
| GET/POST | `/arms`, `/price-book` | Platform.Admin, FinOps | Arms and pricing |
| GET | `/artefacts?kind=&stage=` | ML.Engineer | Registry index |
| POST | `/releases` | ML.Engineer (create), Risk.Approver (approve high-risk) | Start release |
| POST | `/releases/{id}:approve` / `:abort` / `:rollback` | Risk.Approver / Platform.Operator | Release control |
| GET/POST/DELETE | `/freezes` | Platform.Operator | Promotion freezes |
| GET | `/usage?tenant_id=&from=&to=&group_by=` | FinOps.Viewer, Tenant.Viewer (own) | Usage and cost |
| GET | `/audit?tenant_id=&from=&to=&action=` | Risk.Approver, Platform.Admin | Audit query |
| GET | `/audit/model-usage?tenant_id=&from=&to=` | Risk.Approver | FR-ADM-002 report |
| POST | `/tenants/{tenant_id}/deletion-requests` | Tenant.Admin | DSAR deletion (FR-ADM-003) |
| POST | `/cache:invalidate` | Tenant.Admin, Platform.Operator | Invalidate by tenant/task/entry |

## 6. Limits and quotas

| Limit | Default | Configurable |
|-------|---------|--------------|
| Request body | 1 MiB (chat), 200 MB (files) | No |
| Requests/min per tenant per tier | interactive 600, standard 1,200, batch n/a | Yes |
| Tokens/min per tenant per tier | interactive 400k, standard 1M | Yes |
| Concurrent requests per tenant | interactive 64, standard 128 | Yes |
| Batch tokens/day | 500M | Yes |
| Stream idle timeout | 60 s without a token | No |
| Overall request timeout | interactive 120 s, standard 300 s | Per task (≤ max) |

Token-per-minute accounting reserves `prompt_tokens_est + max_tokens` at admission and reconciles with actual usage on completion.

## 7. Error catalog

Envelope (OpenAI-compatible):

```json
{ "error": { "message": "Human readable", "type": "invalid_request_error", "param": "max_tokens", "code": "max_tokens_exceeded" } }
```

| HTTP | `type` | `code` | When | Retryable |
|------|--------|--------|------|-----------|
| 400 | invalid_request_error | `invalid_request` | Schema violation | No |
| 400 | invalid_request_error | `context_length_exceeded` | Prompt + max_tokens > largest eligible arm context | No |
| 400 | invalid_request_error | `unknown_task` | Task tag invalid and tenant `strict_tasks` flag on | No |
| 400 | invalid_request_error | `guardrail_blocked` | Inbound guardrail block (category in `message`, no content echo) | No |
| 401 | authentication_error | `invalid_api_key` | Missing/invalid/revoked/expired key or token | No |
| 403 | permission_error | `insufficient_scope` | Key lacks scope, or role lacks permission | No |
| 403 | permission_error | `tenant_suspended` | Tenant suspended | No |
| 404 | invalid_request_error | `model_not_found` | Unknown model/arm for tenant | No |
| 404 | invalid_request_error | `not_found` | Resource not found (or other tenant's) | No |
| 409 | invalid_request_error | `idempotency_conflict` | Same key, different body | No |
| 412 | invalid_request_error | `version_mismatch` | `If-Match` failed | After re-read |
| 413 | invalid_request_error | `payload_too_large` | Body over limit | No |
| 422 | invalid_request_error | `schema_validation_failed` | Output failed `json_schema` after all cascade arms | Maybe |
| 429 | rate_limit_error | `rate_limit_exceeded` | RPM/TPM/concurrency | Yes, `Retry-After` |
| 429 | rate_limit_error | `budget_exceeded` | Hard budget exhausted | No (until period/budget change) |
| 499 | – | `client_cancelled` | Logged only (client closed) | – |
| 500 | api_error | `internal_error` | Unhandled | Yes |
| 502 | api_error | `upstream_error` | All eligible arms failed | Yes |
| 503 | api_error | `capacity_exceeded` | Admission control rejected | Yes, `Retry-After` |
| 503 | api_error | `output_blocked` | Outbound safety blocked full response (non-stream) | No |
| 504 | api_error | `upstream_timeout` | Arm timeout and no fallback | Yes |

Streaming errors after the first byte are sent as `data: {"error": {...}}` followed by `data: [DONE]`.

## 8. Idempotency, retries and timeouts

- `Idempotency-Key` (≤ 255 chars) stored 24 h per tenant for mutating endpoints; replays return the original response.
- Chat completions are not idempotent; clients may retry on 429/502/503/504 with exponential backoff (SDK default behaviour).
- Gateway → arm: connect timeout 2 s; TTFT timeout per tier (interactive 5 s, standard 15 s); per-arm overall timeout from `arms.timeout_ms`. Retry budget: at most 1 retry per arm and at most 3 arm attempts per request; global retry ratio ≤ 10% of requests per arm (excess → no retry).

## 9. Compatibility test matrix (contract)

| Client | Versions | Tests |
|--------|----------|-------|
| `openai` Python SDK | latest and previous minor | chat (sync/stream), embeddings, files, batches, errors, retries |
| `openai` Node SDK | latest | chat stream, errors |
| LangChain `ChatOpenAI`, LlamaIndex `OpenAI` | latest | chat, tools |
| curl | – | SSE framing |

Contract tests run against `openapi.yaml` with Schemathesis (property-based) and the SDK suites above (TC-API-*).
