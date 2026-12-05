# Observability Specification

| Field | Value |
|-------|-------|
| Status | Draft v0.1 |
| Owner | SRE Lead |
| Requirements | NFR-OBS-001/002, G-3, G-6, FR-REL-003 |
| Stack | OpenTelemetry SDK + Collector · Azure Managed Prometheus · Azure Managed Grafana · Tempo or Application Insights (traces) · Loki or Log Analytics (logs) · DCGM exporter. Locally: OTel Collector, Prometheus, Grafana, Jaeger, Loki via docker compose. |
| Last updated | 2026-12-05 |

## 1. Signals and their jobs

| Signal | Answers | Retention |
|--------|---------|-----------|
| Metrics | Is it healthy? SLOs, capacity, cost, quality trends | 18 months (downsampled after 30 days) |
| Traces | Where did this request spend time? which arm/replica? | 14 days (errors/slow 30 days) |
| Logs | What exactly happened? (structured, redacted) | 30 days hot, 1 year archive |
| Events (lakehouse) | Analytics, training, audit, billing | Per data model |
| Profiles (on demand) | CPU/memory hotspots | Ad hoc (py-spy, Pyroscope optional) |

## 2. SLIs and SLOs

| SLO | Tier | SLI (good events / valid events) | Target | Window |
|-----|------|----------------------------------|--------|--------|
| SLO-1 | Interactive | Requests with TTFT ≤ 800 ms / all successful interactive requests | 95% (i.e. p95 ≤ 800 ms) | 28 d rolling |
| SLO-2 | Interactive | Availability: non-5xx (excluding 503 `capacity_exceeded` counted as bad) / all valid requests | 99.9% | 30 d calendar |
| SLO-3 | Standard | TTFT ≤ 1.5 s | 95% | 28 d |
| SLO-4 | Standard | Availability | 99.9% | 30 d |
| SLO-5 | Batch | Jobs completed within 24 h / jobs submitted | 99.5% | 30 d |
| SLO-6 | All | ITL ≤ tier target (50/80 ms) measured per request p95 | 95% of requests | 28 d |
| SLO-7 | Quality | Hourly judge score per (family, arm) ≥ quality floor | 99% of hours | 28 d |
| SLO-8 | Data | Bronze landing lag ≤ 15 min | 99% of 5-min windows | 28 d |

"Valid" excludes 4xx caused by the client (auth, validation, rate limits, budget). Error budgets are tracked per SLO and **per model version** (for release freezes).

### 2.1 Error budget policy

| Budget consumed (period) | Action |
|--------------------------|--------|
| > 25% in 24 h by one model version | Automatic promotion freeze (FR-REL-003); router shifts traffic to last good version |
| > 50% of monthly | Feature work deprioritised for reliability work on that service |
| 100% | Freeze all non-emergency changes for the service; postmortem required |

Burn-rate alerts (multi-window, multi-burn-rate): page at 14.4× (1 h & 5 min windows) and 6× (6 h & 30 min); ticket at 1× (3 d & 6 h).

## 3. Tracing

- W3C Trace Context end-to-end: client → Front Door → gateway → embedder/Redis/router (in-proc spans) → endpoint picker → vLLM (vLLM OTel tracing enabled with `--otlp-traces-endpoint`) → frontier client.
- Span names: `sopi.request`, `sopi.stage.<stage>`, `chat <model>` (GenAI client span), `sopi.cache.lookup`, `sopi.router.decide`, `sopi.guard.<detector>`.
- Attributes follow OpenTelemetry GenAI semantic conventions: `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.request.max_tokens`, `gen_ai.request.temperature`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.response.finish_reasons`; plus `sopi.tenant_id`, `sopi.task`, `sopi.arm`, `sopi.cache`, `sopi.policy_version`, `sopi.propensity`, `sopi.cost_usd`. **No prompt or completion content in spans** (content capture disabled).
- Sampling (NFR-OBS-001): parent-based; head 10% of successes; tail sampling in the Collector keeps 100% of errors, 100% of requests with TTFT > SLO, 100% with `metadata.trace=full` (rate-limited), 100% of cascades.

## 4. Metrics catalog

Naming: `sopi_<component>_<what>_<unit>`; Prometheus conventions. **Label cardinality rules:** `tenant` label allowed only on low-cardinality counters/histograms (≤ 500 tenants); never `request_id`, `session`, `user`, `prompt`; `task` label only on counters (histograms use `task_family`).

| Metric | Type | Labels | Purpose |
|--------|------|--------|---------|
| `sopi_requests_total` | counter | tenant, api, tier, task_family, arm, status, code | Traffic, errors |
| `sopi_request_duration_seconds` | histogram | api, tier, arm | E2E latency |
| `sopi_ttft_seconds` | histogram | tier, arm, task_family | SLO-1/3 |
| `sopi_itl_seconds` | histogram | tier, arm | SLO-6 |
| `sopi_gateway_overhead_seconds` | histogram | tier | NFR-PERF-004 |
| `sopi_stage_duration_seconds` | histogram | stage | Hotspots |
| `sopi_tokens_total` | counter | tenant, arm, direction (in/out/cached), tier | Volume, cost |
| `sopi_cost_usd_total` | counter | tenant, arm, basis | Spend (online estimate) |
| `sopi_frontier_equiv_usd_total` | counter | tenant | Savings numerator |
| `sopi_cache_lookups_total` | counter | tier (exact/semantic), result, task_family | Hit rate |
| `sopi_semcache_false_hit_ratio` | gauge | task_family | Cache risk |
| `sopi_router_decisions_total` | counter | workload, arm, explored | Traffic share |
| `sopi_router_decision_seconds` | histogram | workload | FR-RTR-009 |
| `sopi_router_rule_hits_total` | counter | rule | Hard-rule activity |
| `sopi_cascade_total` | counter | from_arm, to_arm, reason | Escalations |
| `sopi_breaker_state` | gauge (0 closed, 1 half, 2 open) | arm, region | Arm health |
| `sopi_ratelimit_rejections_total` | counter | tenant, kind (rpm/tpm/concurrency/budget) | Quotas |
| `sopi_admission_rejections_total` | counter | arm, tier | Capacity |
| `sopi_guard_checks_total` | counter | detector, stage, action | Guardrails |
| `sopi_guard_latency_seconds` | histogram | detector | Guardrail cost |
| `sopi_pii_entities_total` | counter | entity_type | PII exposure trend |
| `sopi_events_published_total` / `sopi_events_dropped_total` | counter | topic | Event pipeline |
| `sopi_quality_judge_score` | gauge | task_family, arm, version | Online quality (SLO-7) |
| `sopi_feedback_total` | counter | signal, value_bucket, arm | Feedback |
| `sopi_batch_jobs` | gauge | status | Batch |
| `sopi_release_weight` | gauge | release_id, artefact | Canary state |
| `sopi_promotion_freeze_active` | gauge | scope | Freezes |
| vLLM: `vllm:num_requests_waiting`, `vllm:num_requests_running`, `vllm:kv_cache_usage_perc`, `vllm:time_to_first_token_seconds`, `vllm:inter_token_latency_seconds`, `vllm:num_preemptions_total`, `vllm:prompt_tokens_total`, `vllm:generation_tokens_total` | – | pool, model_name | Engine (names verified per version, TC-OBS-004) |
| DCGM: `DCGM_FI_DEV_GPU_UTIL`, `DCGM_FI_DEV_FB_USED`, `DCGM_FI_PROF_DRAM_ACTIVE`, `DCGM_FI_DEV_XID_ERRORS` | – | gpu, node | GPU health |

Recording rules (examples): `sopi:cache_hit_ratio:5m`, `sopi:slm_traffic_share:1h`, `sopi:cost_per_request:1h`, `sopi:savings_ratio:1d = 1 − cost/frontier_equiv`, `sopi:goodput_rps:5m`.

## 5. Logging

- Structured JSON (one line per event) via `structlog`; fields: `ts`, `level`, `service`, `version`, `region`, `trace_id`, `span_id`, `request_id`, `tenant_id`, `event`, plus event-specific fields.
- **Never log**: raw prompts/completions, API keys, tokens, PII values, placeholder maps. A log processor drops any field named `prompt|messages|content|completion|authorization|api_key` and runs a regex PII scrub as defence in depth; PII canary tests (TC-OBS-006).
- Levels: INFO for request summaries (sampled 10% for successes, 100% errors), WARN for degraded modes, ERROR for failures needing attention.
- Audit events are not logs: they go to `audit_log`.

## 6. Dashboards (Grafana, as code in `deploy/dashboards/`)

| Dashboard | Audience | Key panels |
|-----------|----------|------------|
| Platform overview | All | RPS, error rate, SLO status and budgets, cost/hour, savings ratio, traffic share per arm |
| Gateway | SRE | Stage latencies, overhead p95, rate-limit rejections, breaker states, event pipeline |
| Serving — per pool | SRE | Waiting/running, KV use, TTFT/ITL, preemptions, replicas, GPU util/memory/XID, adapter loads |
| Router | ML | Traffic share by arm/workload, explored share, rule hits, cascade rates, policy versions, reward proxy |
| Cache | Platform | Hit rates per tier/task, false-hit ratio, similarity distribution, prefix-cache hit rate |
| Quality | ML | Judge scores vs floors per family/arm, feedback rates, schema violations, refusal rate, drift (PSI) |
| Releases | ML/SRE | Active releases, weights, step verdicts, freezes |
| FinOps | FinOps/tenants | Cost by tenant/task/arm, frontier-equivalent, savings, budgets, forecast |
| Batch | Platform | Jobs by status, slack, evictions, throughput |
| Guardrails | Security | Checks/actions per detector, PII entity counts, injection detections, fallback use |
| Data pipeline | Data | Landing lag, DQ failures, quarantine counts |

## 7. Alert catalog

Every alert: severity, owner, `runbook_url`, dashboard link (NFR-OBS-002; TC-OBS-005).

| ID | Alert | Condition | Sev | Runbook |
|----|-------|-----------|-----|---------|
| ALR-GW-01 | Upstream errors high | 5xx (502/504) > 2% over 5 min for a tier | Page | RB-01 |
| ALR-GW-02 | SLO fast burn | Burn rate 14.4× (1 h & 5 min) any availability/latency SLO | Page | RB-02 |
| ALR-GW-03 | SLO slow burn | 6× (6 h & 30 min) | Page (business hours) | RB-02 |
| ALR-GW-04 | Redis unavailable / limiter fail-open | Redis errors > 50% for 1 min | Page | RB-03 |
| ALR-GW-05 | Config DB unreachable | PG errors for 2 min | Page | RB-04 |
| ALR-GW-06 | Embedder degraded | Errors > 5% or p95 > 50 ms for 5 min | Ticket | RB-05 |
| ALR-SRV-01 | Queue time high | p95 queue > 1 s for 5 min with max replicas | Page | RB-06 |
| ALR-SRV-02 | KV saturation / preemptions | Preemptions > 1/s for 5 min | Page | RB-06 |
| ALR-SRV-03 | GPU XID error | Any XID 48/63/64/79 | Page | RB-07 |
| ALR-SRV-04 | Pool below min ready replicas | 5 min | Page | RB-07 |
| ALR-RTR-01 | Router decision latency | p95 > 10 ms for 10 min | Ticket | RB-08 |
| ALR-RTR-02 | Online quality drift | Judge score < offline − 0.03 for 2 h (auto-pin applied) | Page ML | RB-09 |
| ALR-RTR-03 | Exploration over cap | Explored share > cap + 0.5 pt for 1 h | Page ML | RB-08 |
| ALR-CCH-01 | Semantic false hits | False-hit ratio > 2% for a task (24 h) | Ticket | RB-10 |
| ALR-GRD-01 | PII in persisted data | DQ PII scan hit | Page Security | RB-11 |
| ALR-GRD-02 | Guardrail detector fallback | Fallback > 10% for 10 min | Ticket | RB-11 |
| ALR-REL-01 | Auto-rollback executed | Any | Page owner | RB-13 |
| ALR-REL-02 | Promotion freeze active > 24 h | – | Ticket | RB-13 |
| ALR-EVL-02 | Schema violations | > 2% for a family over 15 min | Page | RB-09 |
| ALR-DAT-01 | Landing lag | Bronze lag p95 > 15 min for 30 min | Ticket | RB-14 |
| ALR-DAT-02 | Events dropped | Any drop | Page | RB-14 |
| ALR-CST-01 | Spend anomaly | Hourly cost > 2× 7-day same-hour baseline | Ticket FinOps | RB-15 |
| ALR-CST-02 | Frontier burst high | Frontier share > 30% for 6 h | Ticket | RB-15 |
| ALR-BAT-01 | Batch at risk | Any job slack < 2 h | Page (business hours) | RB-16 |
| ALR-SEC-01 | Auth failure spike | 401s > 10× baseline per key/IP | Ticket Security | RB-17 |
| ALR-AUD-01 | Audit chain broken | Daily verifier fails | Page Security | RB-17 |

## 8. Cost observability

Every trace and usage event carries cost; FinOps dashboard shows per tenant/task/arm cost (direct vs allocated), frontier-equivalent, savings ratio, and month-end forecast. Weekly cost report per tenant is generated from `usage_daily` (FR-CST-002) and labelled `direct`/`allocated`.
