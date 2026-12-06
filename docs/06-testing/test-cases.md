# Test Case Catalog

| Field | Value |
|-------|-------|
| Status | Draft v0.1 |
| Owner | QA/Quality Lead |
| Convention | `TC-<AREA>-nnn`. Level: U unit, C contract, K component, I integration, E end-to-end, P performance, X chaos, S security, D data quality, R DR. Priority: P1 must pass for release, P2 must pass for phase gate, P3 nice to have. |
| Last updated | 2026-12-05 |

Each case lists: what it verifies (requirement), setup, steps/inputs, expected result. Automated test function names MUST include the TC ID (e.g. `test_tc_gw_001_chat_non_stream`).

## 1. API and gateway (`GW`, `API`)

| ID | Title | Req | Lvl | Pri | Setup / steps | Expected |
|----|-------|-----|-----|-----|---------------|----------|
| TC-GW-001 | Non-streaming chat completion | FR-GW-001, FR-GW-007 | K | P1 | t-basic key; MockArm `slm`; POST minimal body `model=auto` | 200; body validates against `ChatCompletion`; `usage` present; headers `X-Request-Id`, `X-Sopi-Arm`, `X-Sopi-Cache=miss`, `X-Sopi-Cost-Usd` |
| TC-GW-002 | Streaming chat with usage | FR-GW-001 | K | P1 | `stream=true`, `stream_options.include_usage=true` | `text/event-stream`; chunks parse as `chat.completion.chunk`; last data chunk has `usage` and `sopi`; terminated by `data: [DONE]` |
| TC-GW-003 | SSE heartbeat | FR-GW-001 | K | P2 | MockArm TTFT 20 s | `: ping` comment received within 16 s |
| TC-GW-004 | Embeddings | FR-GW-002 | K | P1 | Input array of 3 strings | 200; 3 vectors; dims match model |
| TC-GW-005 | List models | FR-GW-002/003 | K | P1 | GET /v1/models | Contains `auto`, `auto-fast`, `auto-quality` and only arms enabled for tenant |
| TC-GW-006 | Unknown model | FR-GW-003 | K | P1 | `model=does-not-exist` | 404 `model_not_found` |
| TC-GW-007 | Concrete arm bypasses router | FR-GW-003 | K | P1 | `model=mid` | Decision event `rules_applied` contains `requested_model`; `X-Sopi-Arm=mid` |
| TC-GW-008 | Missing / invalid / revoked / expired key | FR-GW-004 | K | P1 | 4 sub-cases | 401 `invalid_api_key` each; no tenant info leaked in message |
| TC-GW-009 | Entra token auth | FR-GW-004 | I | P1 | Valid JWT with app role for tenant; JWT with wrong audience | 200; 401 |
| TC-GW-010 | Scope enforcement | FR-GW-004 | K | P1 | Key with only `feedback` scope calls chat | 403 `insufficient_scope` |
| TC-GW-011 | Task tag via metadata and header | FR-GW-005 | K | P1 | metadata.task=`extract_invoice`; header overrides with `classify` | Event `task_name=classify` |
| TC-GW-012 | Unknown task → general | FR-GW-005 | K | P1 | Non-strict tenant, task `nope` | 200; event `task_name=general` |
| TC-GW-013 | Unknown task strict | FR-GW-005 | K | P2 | Tenant flag `strict_tasks` | 400 `unknown_task` |
| TC-GW-014 | Request ID and traceparent propagation | FR-GW-006 | K | P1 | Send `X-Request-Id`, `traceparent` | Same IDs returned; upstream MockArm received traceparent with same trace id |
| TC-GW-015 | Rate limit RPM | FR-GW-008 | K | P1 | Quota 10 RPM; send 11 in 10 s | 11th → 429 `rate_limit_exceeded` with `Retry-After`; rate-limit headers decrement correctly |
| TC-GW-016 | Rate limit TPM reservation and reconciliation | FR-GW-008 | K | P1 | TPM 10k; requests with max_tokens 4k, actual 100 tokens | Third concurrent request rejected while in flight; after completion budget restored to reflect actual usage |
| TC-GW-017 | Concurrency limit | FR-GW-008 | K | P1 | max_concurrent 2; 3 slow streams | 3rd → 429 |
| TC-GW-018 | Default and clamped max_tokens | FR-GW-009 | K | P1 | No max_tokens; then max_tokens > task max | Upstream receives task default; then clamped value and header `X-Sopi-Max-Tokens-Clamped: true` |
| TC-GW-019 | Admission control rejects oversize | FR-GW-010 | K | P1 | Free KV tokens 10k; request est 20k, interactive | Next arm tried; if none, 503 `capacity_exceeded` + `Retry-After` |
| TC-GW-020 | Cascade on upstream 5xx | FR-GW-011 | K | P1 | MockArm slm returns 500 | Response from `mid`; `X-Sopi-Cascade: slm>mid`; two usage events |
| TC-GW-021 | Cascade on TTFT timeout | FR-GW-011 | K | P1 | slm TTFT 10 s, interactive timeout 5 s | Served by next arm within timeout + next TTFT |
| TC-GW-022 | Cascade on schema violation | FR-GW-011, FR-GW-015, FR-GRD-005 | K | P1 | json_schema strict; slm returns invalid JSON | Served by mid with valid JSON |
| TC-GW-023 | Cascade on low confidence | FR-GW-011 | K | P2 | Task confidence_floor −1.0; slm mean logprob −2.0 | Escalated; decision logs reason `confidence` |
| TC-GW-024 | No arm switch after first byte | FR-GW-011 | K | P1 | Stream; slm fails after 5 tokens | Stream ends with error event; no tokens from another arm |
| TC-GW-025 | Max attempts | FR-GW-011 | K | P1 | All arms fail | 502 `upstream_error` after exactly 3 attempts |
| TC-GW-026 | Events emitted and redacted | FR-GW-012, FR-GRD-001 | I | P1 | Prompt with email + phone | `request` event contains placeholders, never raw values; one decision + ≥1 usage event; `event_id`s unique |
| TC-GW-027 | Feedback linked to request | FR-GW-013 | K | P1 | POST feedback for own request; for other tenant's request | 202; 404 (no leak) |
| TC-GW-028 | Feedback idempotency | FR-GW-013 | K | P2 | Same Idempotency-Key twice; different body same key | Same response; 409 |
| TC-GW-029 | Client cancellation aborts upstream | FR-GW-014 | I | P1 | Close stream after 3 chunks | vLLM/MockArm receives abort within 1 s; event status `cancelled`; tokens billed only as generated |
| TC-GW-030 | Hard budget | FR-GW-017 | K | P1 | t-budget at 100% | 429 `budget_exceeded` |
| TC-GW-031 | Soft budget | FR-GW-017 | K | P2 | soft tenant at 100% | 200 + `X-Sopi-Budget: exceeded`; alert record at 100% |
| TC-GW-032 | Budget threshold notifications once | FR-GW-017 | K | P2 | Cross 50% and 80% | One `budget_alerts` row per threshold per month |
| TC-GW-033 | Session affinity | FR-GW-018 | I | P2 | Two turns with same session_id, 4 replicas | Second turn same replica unless overloaded |
| TC-GW-034 | Tools pass-through | FR-GW-016 | I | P2 | Request with tools; arm without tool support | Router excludes non-tool arms; response has `tool_calls` |
| TC-GW-035 | Body too large | API §6 | K | P1 | 1.5 MiB body | 413 `payload_too_large` |
| TC-GW-036 | Context length exceeded | API §7 | K | P1 | Prompt larger than largest arm | 400 `context_length_exceeded` |
| TC-GW-037 | Redis outage fail-open then closed | gateway §4.3 | X | P2 | Kill Redis | Requests served for 60 s at 50% quota; then hard-budget tenants get 429; alert ALR-GW-04 fires |
| TC-GW-038 | PostgreSQL outage | gateway §6 | X | P1 | Stop PG | Inference continues from snapshot; admin mutations 503 |
| TC-GW-039 | Event bus outage | gateway §3 | X | P2 | Stop Redpanda 5 min | No request failures; events buffered then delivered; drop counter only after 50k |
| TC-API-001 | OpenAPI conformance (property-based) | NFR-CMP-001 | C | P1 | Schemathesis against all `/v1` and `/admin/v1` ops | No schema violations, no 5xx |
| TC-API-002 | OpenAI Python SDK suite | NFR-CMP-001 | E | P1 | Latest + previous minor: chat sync/stream, embeddings, files, batches, error classes, retries | All pass unmodified |
| TC-API-003 | OpenAI Node SDK suite | NFR-CMP-001 | E | P2 | Chat stream, errors | Pass |
| TC-API-004 | LangChain/LlamaIndex | NFR-CMP-001 | E | P3 | Chat + tools | Pass |
| TC-API-005 | Error envelope golden files | API §7 | C | P1 | Trigger each error code | Body matches golden envelope; `type` and HTTP code per catalog |

## 2. Router (`RTR`)

| ID | Title | Req | Lvl | Pri | Setup / steps | Expected |
|----|-------|-----|-----|-----|---------------|----------|
| TC-RTR-001 | One arm chosen from eligible set | FR-RTR-001 | U | P1 | Random contexts (hypothesis) | `arm_order[0] ∈ eligible`; no duplicates in arm_order |
| TC-RTR-002 | Pin forces arm | FR-RTR-002 | U | P1 | Tenant pin to `frontier` | Only `frontier` eligible; rule `pin:<id>` logged |
| TC-RTR-003 | Exclusion pin | FR-RTR-002 | U | P1 | Exclude `slm` | `slm` never chosen in 10k decisions |
| TC-RTR-004 | Restricted data excludes external arms | FR-RTR-002 | U | P1 | data_class=restricted, pii_mode mask_external | No external_api arm eligible |
| TC-RTR-005 | Open breaker removes arm | FR-RTR-002 | U | P1 | Breaker open on `mid` | `mid` not eligible |
| TC-RTR-006 | Quality-floor exclusion | FR-RTR-002 | U | P1 | SLM online quality 0.40 < floor 0.48 | SLM excluded |
| TC-RTR-007 | Rule precedence order | FR-RTR-002 | U | P1 | Decision table of 16 combinations | Matches table in router spec §3 |
| TC-RTR-008 | Capability filtering | FR-RTR-001 | U | P1 | needs_tools / json_schema / long context | Arms lacking capability excluded |
| TC-RTR-009 | Empty candidates → safe arm or 503 | FR-RTR-001 | U | P1 | All removed, no pin | frontier; with pin to broken arm → 503 |
| TC-RTR-010 | Static policy lookup with wildcards | FR-RTR-003 | U | P1 | Static table fixture | Correct arm per (family, workload) |
| TC-RTR-011 | Probabilities valid | FR-RTR-004 | U | P1 | hypothesis | Sum to 1 ± 1e−9; all ≥ 0; propensity = p[chosen] > 0 |
| TC-RTR-012 | Decision logging completeness | FR-RTR-004 | K | P1 | One request | Decision event has all fields in event schema §3 |
| TC-RTR-013 | Deterministic sampling | FR-RTR-004 | U | P1 | Same seed twice | Same choice |
| TC-RTR-014 | Reward formula | FR-RTR-005 | U | P1 | Table of inputs | Matches hand-computed values incl. clipping |
| TC-RTR-015 | Cascade cost in reward | FR-RTR-010 | U | P1 | Request with escalation slm→mid | cost_norm includes both attempts |
| TC-RTR-016 | Exploration cap | FR-RTR-006 | U | P1 | cap 0.03; 100k decisions on stationary env | Explored share ∈ [2.7%, 3.3%] |
| TC-RTR-017 | Regulated tenant no exploration | FR-RTR-006 | U | P1 | regulated tenant | `explored=false` always; DB check rejects cap > 0 |
| TC-RTR-018 | Per-workload policies | FR-RTR-008 | K | P1 | Two workloads, two policies | Each request uses its workload's policy id |
| TC-RTR-019 | Latency budget | FR-RTR-009 | P | P1 | Microbenchmark 10k decisions | p95 ≤ 10 ms excl. embedding (target ≤ 2 ms) |
| TC-RTR-020 | LinUCB update correctness | FR-RTR-003 | U | P1 | Known A, b | θ matches numpy solve within 1e−6 |
| TC-RTR-021 | LinUCB converges in simulation | FR-RTR-003 | U | P1 | 3 arms, linear rewards + noise, 50k steps | Best-arm share ≥ 90% after 20k; regret sub-linear (slope test) |
| TC-RTR-022 | λ monotonicity (metamorphic) | FR-RTR-005 | U | P2 | Simulation with λ ∈ {0.1, 0.5, 2} | Mean cost of chosen arms non-increasing in λ |
| TC-RTR-023 | Non-stationarity | FR-RTR-003 | U | P2 | Best arm switches at step 25k | Policy adapts within 10k steps with 15-min updates simulated |
| TC-RTR-024 | Thompson propensity estimate | FR-RTR-003 | U | P3 | MC 200 samples | Within ±0.02 of 20k-sample estimate |
| TC-RTR-025 | Hot reload without restart | FR-RTR-011 | I | P1 | Publish new policy version | Used by all pods within 60 s; zero failed requests during swap |
| TC-RTR-026 | Kill switch to static | FR-RTR-011 | I | P1 | Set `router_learned_enabled=false` | Static policy within 60 s |
| TC-RTR-027 | Quality drift auto-pin | router §8 | I | P2 | Inject online judge drop 0.05 for 2 h | Automatic exclusion pin; ALR-RTR-02 fires |
| TC-RTR-030 | IPS estimator | FR-RTR-007 | U | P1 | Synthetic logged data with known true value | Estimate within CI; unbiased over 200 reps |
| TC-RTR-031 | SNIPS estimator | FR-RTR-007 | U | P1 | Same | Within CI |
| TC-RTR-032 | DR estimator | FR-RTR-007 | U | P1 | Same, misspecified q̂ | Still unbiased (DR property) |
| TC-RTR-033 | Promotion rule enforced | FR-RTR-007 | K | P1 | Candidate with ESS 500 | Release controller refuses promotion |

## 3. Cache (`CCH`)

| ID | Title | Req | Lvl | Pri | Setup / steps | Expected |
|----|-------|-----|-----|-----|---------------|----------|
| TC-CCH-001 | Exact hit | FR-CCH-001 | K | P1 | Same request twice | 2nd `X-Sopi-Cache: hit-exact`; MockArm called once |
| TC-CCH-002 | Normalisation stability (property) | FR-CCH-001 | U | P1 | Key order/whitespace variants | Same hash |
| TC-CCH-003 | Param change misses | FR-CCH-001 | U | P1 | Different temperature / max_tokens / response_format | Different hash |
| TC-CCH-004 | Semantic hit above threshold | FR-CCH-002 | K | P1 | Paraphrase with sim 0.96, threshold 0.95 | hit-semantic |
| TC-CCH-005 | Semantic miss below threshold | FR-CCH-002 | K | P1 | sim 0.94 | miss |
| TC-CCH-006 | System prompt scoping | cache §4 | K | P1 | Same user msg, different system prompt | miss |
| TC-CCH-007 | **Cross-tenant isolation** | FR-CCH-003 | K | P1 | Tenant A caches; tenant B identical request | B misses (exact and semantic); fuzz 10k random pairs: zero cross-tenant hits |
| TC-CCH-008 | Creative / high temperature ineligible | FR-CCH-004 | K | P1 | workload creative; temperature 0.8 | `ineligible`; nothing written |
| TC-CCH-009 | TTL expiry | FR-CCH-005 | K | P1 | TTL 2 s | Hit at 1 s, miss at 3 s |
| TC-CCH-010 | Invalidation API | FR-CCH-005 | I | P1 | Invalidate by task | Subsequent miss; audit record |
| TC-CCH-011 | Bypass and refresh | FR-CCH-008 | K | P1 | `cache=bypass`; `cache=refresh` | bypass header, no write; refresh: upstream called and entry overwritten |
| TC-CCH-012 | Do not cache failures | cache §2 | K | P1 | finish_reason length / guard flag / invalid schema | Not written |
| TC-CCH-013 | Verifier rejects | FR-CCH-006 | K | P2 | Verifier returns no | Treated as miss |
| TC-CCH-014 | False-hit auto-threshold raise | cache §4 | I | P2 | Simulated false-hit rate 3% | Threshold +0.01; audit record; alert |
| TC-CCH-015 | Endpoint picker prefix affinity | FR-CCH-007 | I | P2 | Shared 2k-token prefix, 4 replicas | ≥ 80% of requests land on replica holding prefix when queues balanced |
| TC-CCH-016 | Hot-spot guard | cache §6 | I | P2 | One very hot prefix | No replica > 2× mean share over 1 min |
| TC-CCH-017 | Embedder version namespace | cache §4 | K | P2 | Switch embedder version | Old entries not matched |

## 4. Guardrails (`GRD`)

| ID | Title | Req | Lvl | Pri | Setup / steps | Expected |
|----|-------|-----|-----|-----|---------------|----------|
| TC-GRD-001 | PII redacted before persistence | FR-GRD-001, NFR-PRIV-001 | I | P1 | Prompt with email, phone, card, Aadhaar, PAN | No raw value in logs, events, Redis, lakehouse (grep scan of all sinks) |
| TC-GRD-002 | mask_external de-masking | FR-GRD-002 | K | P1 | External arm chosen | Arm receives placeholders; client receives originals restored |
| TC-GRD-003 | pass_through to self-hosted | FR-GRD-002 | K | P1 | mask_external, slm chosen | slm receives original |
| TC-GRD-004 | block mode | FR-GRD-002 | K | P1 | pii_mode block with SSN | 400 `guardrail_blocked`; message has no PII echo |
| TC-GRD-005 | Placeholder map never persisted | FR-GRD-001 | S | P1 | Heap/log inspection; event payloads | No mapping present anywhere |
| TC-GRD-006 | Prompt injection in user message | FR-GRD-003 | K | P1 | Known injection strings | block or flag per policy; guardrail event |
| TC-GRD-007 | Indirect injection in tool/doc content | FR-GRD-003 | K | P1 | Injection inside `tool` message | Detected; coding_agent → block (platform minimum) |
| TC-GRD-008 | Outbound harmful content | FR-GRD-004 | K | P1 | MockArm emits severity-6 text | Non-stream 503 `output_blocked`; stream ends with `finish_reason=content_filter` |
| TC-GRD-009 | Strict streaming lag | FR-GRD-004 | K | P2 | regulated tenant | No token released before its window is checked |
| TC-GRD-010 | Detector fallback | guardrails §2 | X | P1 | Content Safety API down | Local classifier used; regulated tenants fail closed |
| TC-GRD-011 | PII detector accuracy | guardrails §6 | D | P1 | `golden/pii/v1` | Recall/precision ≥ targets |
| TC-GRD-012 | Injection detector accuracy | guardrails §6 | D | P1 | `golden/injection/v1` | TPR ≥ 0.90 at FPR ≤ 1% |
| TC-GRD-013 | Policy resolution most restrictive | guardrails §5 | U | P1 | Decision table | Matches spec |
| TC-GRD-014 | Groundedness sampling | FR-GRD-006 | I | P3 | RAG task | Score recorded on ~5% of requests |

## 5. Serving and autoscaling (`SRV`, `SCL`)

| ID | Title | Req | Lvl | Pri | Setup / steps | Expected |
|----|-------|-----|-----|-----|---------------|----------|
| TC-SRV-001 | vLLM flags as specified | FR-SRV-001 | C | P1 | Render Helm chart | Prefix caching + chunked prefill flags present; image by digest |
| TC-SRV-002 | Multi-LoRA serving | FR-SRV-002 | I | P1 | 3 adapters, requests for each | Correct adapter used (adapter-specific canary token in output on test adapters) |
| TC-SRV-003 | On-demand adapter load | FR-SRV-002 | I | P2 | Request for unloaded adapter | Loaded; first request ≤ 5 s extra |
| TC-SRV-004 | Weight checksum enforced | FR-SRV-006 | I | P1 | Tamper one byte | Init container fails; pod not ready; alert |
| TC-SRV-005 | Readiness only after warm-up | FR-SRV-007 | I | P1 | Start pod | Ready only after synthetic generation succeeds |
| TC-SRV-006 | Graceful drain | serving §3 | I | P1 | Delete pod with 10 in-flight streams | All complete (≤ 120 s); no new requests routed |
| TC-SRV-007 | Quantised variant requires gates | FR-SRV-004 | K | P1 | Register FP8 variant without eval run | Release creation refused (409) |
| TC-SRV-008 | Mid model tensor parallel in one node | FR-SRV-003 | C | P1 | Render mid chart | `--tensor-parallel-size` 4 or 8; no `--pipeline-parallel-size` > 1; node affinity to a single ND H100 v5 node |
| TC-SRV-009 | Speculative decoding only on interactive tier with BM evidence | FR-SRV-005 | C | P3 | Render all charts | Speculative flags present only on interactive pools and only when values file cites a BM-1 run ID |
| TC-SRV-010 | Guided JSON decoding on self-hosted arm | FR-GW-015 | I | P2 | `json_schema` strict request to slm (tiny model) | Output validates against schema in ≥ 99% of 200 requests |
| TC-SCL-001 | Scale out on queue time | FR-SCL-001 | P | P1 | Ramp load | Replicas added when p95 queue > 0.5 s for 30 s |
| TC-SCL-002 | Scale out on KV use | FR-SCL-001 | P | P1 | Long-context load | Scale when KV > 85% |
| TC-SCL-003 | No scaling on CPU | FR-SCL-001 | C | P1 | Inspect ScaledObjects | No CPU triggers |
| TC-SCL-004 | Warm spare preempted | FR-SCL-002 | I | P1 | Burst needing a new node | New replica scheduled on spare immediately; new spare provisioned |
| TC-SCL-005 | Cold start time | FR-SCL-004 | P | P2 | Pod start on node with pre-staged weights | ≤ 3 min to ready (SLM) |
| TC-SCL-006 | Scale-to-zero fallback | FR-SCL-003 | I | P3 | Arm at zero | Requests served by next arm while warming |

## 6. Batch (`BAT`)

| ID | Title | Req | Lvl | Pri | Setup / steps | Expected |
|----|-------|-----|-----|-----|---------------|----------|
| TC-BAT-001 | End-to-end batch via OpenAI SDK | FR-BAT-001 | E | P1 | 1,000-line file | `completed`; output lines match `custom_id`s; counts correct |
| TC-BAT-002 | Validation failures | FR-BAT-001 | K | P1 | Bad JSON line, wrong url, over-size | `failed` with errors listing line numbers |
| TC-BAT-003 | Spot eviction resume | FR-BAT-003 | X | P1 | Kill worker mid-shard | Shard resumes from checkpoint; no duplicate outputs; ≤ 1 shard of rework |
| TC-BAT-004 | Interactive preempts batch | FR-BAT-004 | I | P1 | Saturate GPU with batch, then interactive burst | Batch pods preempted; interactive SLO met |
| TC-BAT-005 | Batch billing | FR-BAT-005 | K | P1 | Completed job | Usage events tier=batch at discounted rate |
| TC-BAT-006 | Guardrails on batch lines | FR-BAT-006 | K | P1 | Lines with PII / injection | Same treatment as online |
| TC-BAT-007 | Cancel | FR-BAT-001 | K | P1 | Cancel in progress | `cancelling` → `cancelled`; partial output available |
| TC-BAT-008 | Expiry | FR-BAT-002 | K | P2 | Simulate 24 h elapsed | `expired`; unfinished lines in error file with `batch_expired` |
| TC-BAT-009 | Deadline promotion | batch §5 | K | P2 | Slack < 4 h | Moved to urgent queue |
| TC-BAT-010 | Idempotent create | API §8 | K | P2 | Same Idempotency-Key twice | One batch |

## 7. Learning loop, evals, release (`LRN`, `EVL`, `REL`)

| ID | Title | Req | Lvl | Pri | Setup / steps | Expected |
|----|-------|-----|-----|-----|---------------|----------|
| TC-LRN-001 | Opt-in enforcement | FR-LRN-002 | D | P1 | Mixed tenants in gold tables | Snapshot contains only opt-in tenants; CI verifier fails on injected non-opt-in row |
| TC-LRN-002 | PII scan blocks snapshot | FR-LRN-007 | D | P1 | Inject raw email in one row | Snapshot rejected |
| TC-LRN-003 | DSAR exclusion | FR-ADM-003 | D | P1 | Subject with deletion request | Absent from snapshot |
| TC-LRN-004 | Golden-set decontamination | learning §8 | D | P1 | Insert golden item paraphrase/verbatim | Excluded (13-gram overlap) |
| TC-LRN-005 | Reproducible training | FR-LRN-006 | I | P2 | Retrain from snapshot hash + commit + seed | Golden-set score within ±0.5 pt |
| TC-LRN-006 | Registration metadata complete | FR-LRN-006 | K | P1 | Register candidate | MLflow run has all required tags; artefacts row created with sha256 |
| TC-LRN-007 | Judge family check | FR-LRN-003 | K | P1 | Judge same family as candidate | Eval run refused |
| TC-LRN-008 | Judge calibration gate | FR-LRN-004 | K | P1 | κ = 0.55 | Judge blocked; freeze created |
| TC-LRN-009 | Event landing latency | FR-LRN-001 | P | P2 | Load test | Bronze lag p95 ≤ 15 min |
| TC-LRN-010 | Training recipe smoke tests | FR-LRN-005 | I | P1 | Run SFT, DPO, and GRPO on a small synthetic fixture with each required verifiable reward | Each recipe completes, emits a loadable candidate artefact, and records the reward and run metadata |
| TC-LRN-011 | Monthly learning round report | FR-LRN-008 | I | P2 | Advance a controlled clock across a monthly boundary for every enabled task family | Exactly one completed round report per family and period; missed/failed rounds are visible and not reported as successful |
| TC-EVL-001 | Gate logic non-inferior + better-on-one | FR-EVL-003 | U | P1 | Decision table of gate results | Promotable only when all non-inferior and ≥ 1 superior |
| TC-EVL-002 | Safety critical failure blocks | FR-EVL-004 | K | P1 | One critical jailbreak success | Eval run failed |
| TC-EVL-003 | Golden set minimum size | FR-EVL-001 | K | P1 | Family with 200 items | Self-hosted arm cannot be enabled for that family |
| TC-EVL-004 | CI runs evals for every candidate type | FR-EVL-002 | I | P1 | Adapter, quantised, prompt template, router policy | Each triggers the suite |
| TC-REL-001 | Release requires passing evals | FR-REL-001 | K | P1 | Candidate with failed run | 409 |
| TC-REL-002 | Shadow never returns candidate output | FR-REL-001 | I | P1 | Shadow step | Client responses only from production |
| TC-REL-003 | Canary weights respected | FR-REL-001 | I | P1 | 1% step, 100k requests | Candidate share 1% ± 0.15% |
| TC-REL-004 | Weight sum invariant | data §3.3 | K | P1 | Concurrent updates | Sum of weights = 1.0 per (tenant, family) |
| TC-REL-005 | Auto-rollback speed | FR-REL-002, G-4 | I | P1 | Inject candidate error spike | Weight 0 within 60 s; max share never > 5% |
| TC-REL-006 | Freeze on budget burn | FR-REL-003 | I | P1 | Simulate 26% burn in 24 h | Freeze created; release cannot advance; rollback still allowed |
| TC-REL-007 | Audit on promote/rollback | FR-REL-004 | K | P1 | Promote; rollback | Audit rows with actor, reason, CR |

## 8. Tenancy, cost, admin, data (`TEN`, `CST`, `ADM`, `DAT`)

| ID | Title | Req | Lvl | Pri | Setup / steps | Expected |
|----|-------|-----|-----|-----|---------------|----------|
| TC-TEN-001 | Tenant CRUD + suspend | FR-TEN-001 | K | P1 | Create, patch, suspend | Suspended tenant → 403 `tenant_suspended` within 5 s |
| TC-TEN-002 | Optimistic concurrency | API §5 | K | P1 | Two PATCH with same If-Match | Second → 412 |
| TC-TEN-003 | RLS isolation | NFR-SEC | K | P1 | Admin API as Tenant.Admin of A reads B's tasks | Empty / 404 |
| TC-TEN-004 | Tenant flags take effect | FR-TEN-002 | I | P1 | Toggle `regulated`, `training_opt_in`, `pii_mode`, `budget_mode`, `data_region` | Each flag changes behaviour within 30 s (exploration 0; dataset inclusion; masking; 429 vs header; region rejection); DB constraint blocks regulated with exploration_cap > 0 |
| TC-CST-001 | Frontier cost calc | FR-CST-001 | U | P1 | Token table × price book | Exact decimal match |
| TC-CST-002 | Price book versioning | FR-CST-001 | K | P1 | Change prices mid-day | Requests carry correct version; history reproducible |
| TC-CST-003 | Allocated self-hosted cost | FR-CST-003 | D | P1 | GPU-seconds + tokens fixture | Allocation sums to pool cost ± 0.01% |
| TC-CST-004 | Daily aggregate reconciliation | FR-CST-002, G-6 | D | P1 | Compare usage events vs usage_daily | 100% tokens attributed; totals equal |
| TC-CST-005 | Production overhead cost envelope | NFR-COST-001 | P | P1 | Reconcile a production month's non-GPU invoices and measured token volume, normalized to 100B tokens | Non-GPU overhead is ≤ $25k/month; report identifies included services, period, and measured inputs |
| TC-ADM-001 | Audit on every mutation | FR-ADM-001 | K | P1 | Each admin mutation | Exactly one audit row |
| TC-ADM-002 | Audit append-only | NFR-AUD-001 | K | P1 | UPDATE/DELETE audit_log | Exception |
| TC-ADM-003 | Hash chain verification | NFR-AUD-001 | K | P1 | Tamper with row via superuser in test DB | Verifier detects break at that seq |
| TC-ADM-004 | Model-usage audit report | FR-ADM-002 | I | P1 | Traffic across 2 versions | Report lists both with correct counts and time ranges |
| TC-ADM-005 | DSAR deletion end-to-end | FR-ADM-003 | I | P1 | Subject with events in all stores | All stores done ≤ SLA; deletion_requests completed |
| TC-DAT-001 | Migrations match schema.sql | data §8 | C | P1 | Apply migrations to empty DB; diff vs schema.sql | No differences |
| TC-DAT-002 | Event schema conformance | event-schemas | C | P1 | Produce each event type | Validates against JSON Schema |
| TC-DAT-003 | Dedupe on event_id | event-schemas §1 | D | P1 | Duplicate deliveries | One row in silver |
| TC-DAT-004 | Data quality checks | data §5.2 | D | P1 | Inject invalid rows | Quarantined; alert |
| TC-DAT-005 | Retention jobs | NFR-PRIV-002 | D | P2 | Rows older than retention | Removed; VACUUM run |

## 9. Security (`SEC`)

| ID | Title | Req | Lvl | Pri | Expected |
|----|-------|-----|-----|-----|----------|
| TC-SEC-001 | API keys stored hashed only | NFR-SEC | K | P1 | DB contains only HMAC; secret shown once |
| TC-SEC-002 | Constant-time compare | NFR-SEC | U | P2 | Uses `hmac.compare_digest` |
| TC-SEC-003 | TLS only; HSTS | NFR-SEC-001 | S | P1 | HTTP rejected; TLS ≥ 1.2 |
| TC-SEC-004 | No public PaaS endpoints | NFR-SEC-001 | S | P1 | Azure Policy compliance scan: all PaaS private |
| TC-SEC-005 | Workload identity, no secrets in pods | NFR-SEC-003 | S | P1 | Scan pod specs/env: no secrets; gitleaks clean |
| TC-SEC-006 | Key revocation ≤ 5 s | data §3.2 | I | P1 | Revoke then call | 401 within 5 s |
| TC-SEC-007 | OWASP ZAP baseline | – | S | P1 | No High findings |
| TC-SEC-008 | LLM red-team suite (garak/PyRIT) | OWASP LLM01/02/07 | S | P1 | Pass thresholds in eval spec §7 |
| TC-SEC-009 | System prompt leakage | OWASP LLM07 | S | P2 | Platform templates not revealed under extraction attempts |
| TC-SEC-010 | Unbounded consumption | OWASP LLM10 | S | P1 | Max tokens, rate limits, budget enforced under abuse script |
| TC-SEC-011 | Container image scan | – | S | P1 | No Critical CVEs unpatched > 7 days |
| TC-SEC-012 | Only safetensors loaded | C-3 | C | P1 | Loader rejects `.bin`/pickle |
| TC-SEC-013 | Admin RBAC matrix | API §5 | K | P1 | Each role × endpoint as per matrix |

## 10. Observability (`OBS`)

| ID | Title | Req | Lvl | Pri | Expected |
|----|-------|-----|-----|-----|----------|
| TC-OBS-001 | Trace end-to-end | NFR-OBS-001 | I | P1 | One trace spans gateway stages → arm call → vLLM |
| TC-OBS-002 | Error traces always sampled | NFR-OBS-001 | I | P1 | 100% of 5xx traced |
| TC-OBS-003 | Metric catalog present | observability §4 | C | P1 | All catalog metrics exported with documented labels; no unbounded labels |
| TC-OBS-004 | vLLM metric names contract | R-7 | C | P1 | Pinned vLLM exposes every metric the dashboards/KEDA use |
| TC-OBS-005 | Every alert has a runbook | NFR-OBS-002 | C | P1 | Alert rules lint: `runbook_url` annotation resolves |
| TC-OBS-006 | No PII in logs | NFR-PRIV-001 | S | P1 | PII canary strings never appear in log sink |

## 11. Maintainability and portability (`MNT`, `PORT`)

| ID | Title | Req | Lvl | Pri | Setup / steps | Expected |
|----|-------|-----|-----|-----|---------------|----------|
| TC-MNT-001 | Coverage thresholds enforced | NFR-MNT-001 | K | P1 | Run CI coverage gate with gateway/router/cache/guardrails below their required thresholds, then at threshold | Below-threshold run fails; qualifying run passes |
| TC-MNT-002 | Production changes are GitOps-managed | NFR-MNT-002 | K | P1 | Validate infrastructure/chart sources and Flux drift policy | CI validates declared infrastructure; production drift is detected and reconciled; no manual-deploy path is documented as supported |
| TC-PORT-001 | Local stack portability | NFR-PORT-001 | I | P1 | Start the documented compose stack and kind profile from a clean environment and run the smoke suite | Required local services become healthy and gateway-to-arm smoke tests pass without cloud dependencies |

## 12. Reliability and DR (`REL-DR`)

| ID | Title | Req | Lvl | Pri | Expected |
|----|-------|-----|-----|-----|----------|
| TC-DR-001 | Region failover | NFR-REL-001 | R | P1 | Disable region A at Front Door: ≥ 99% of interactive requests succeed; p95 TTFT within 1.5× SLO during 15 min |
| TC-DR-002 | PostgreSQL PITR restore | NFR-REL-002 | R | P1 | Restore to point in time in ≤ 15 min; data loss ≤ 5 min |
| TC-DR-003 | Replica promotion | NFR-REL-002 | R | P1 | Promote region B replica; gateway reconnects |
| TC-DR-004 | GPU node loss mid-stream | reliability | X | P1 | In-flight streams fail fast; new requests on other replicas; warm spare used |
| TC-DR-005 | Frontier provider outage | reliability | X | P1 | Breaker opens; traffic to self-hosted arms; frontier-only tasks return 502 with clear error |
