# Product Requirements Document (PRD)

| Field | Value |
|-------|-------|
| Product | Self-Optimizing LLM Inference Platform (`sopi`) |
| Document version | 0.3 (Draft) — initial workload and production-readiness boundary clarified |
| Owner | Alok Ranjan |
| Reviewers | Platform Eng Lead, ML Lead, Security Lead, FinOps, SRE Lead (see [Governance](../10-governance/governance.md)) |
| Last updated | 2026-12-06 |

---

## 1. Summary

An OpenAI-compatible inference platform on Azure Kubernetes Service (AKS) that sends every request to the cheapest model that can answer it well. It serves open models on vLLM, keeps frontier APIs in the loop for the hardest requests, and gets cheaper and better over time by learning from its own traffic through three loops:

1. **Serving loop:** more tokens per GPU-hour (continuous batching, prefix caching, quantisation, multi-LoRA, speculative decoding).
2. **Routing loop:** lower cost per request (exact and semantic cache, then a contextual-bandit router across a fine-tuned small model, a mid model and frontier APIs).
3. **Learning loop:** small models good enough to take more traffic (feedback and LLM-judge labels feed SFT, DPO and GRPO, gated by evals and shipped by canary).

**Design target (MODELLED, not measured):** 50 to 70% lower cost per resolved request than an all-frontier-API baseline, at equal or better task quality, with p95 time-to-first-token (TTFT) under 800 ms for interactive traffic.

## 2. Problem statement

Enterprises that standardise on one frontier API pay frontier prices for every request, including the 60 to 80% that are routine (classification, extraction, short summaries, templated answers). Self-hosting fixes the price but brings GPU idle cost, quality risk and operational load. Teams lack:

- A single endpoint that hides model choice and lets the platform optimise it.
- Evidence, per task, that a cheaper model is good enough.
- Cost attribution per team, model and feature.
- A safe, governed way to improve small models from production traffic without leaking PII or shipping regressions.

## 3. Goals and success metrics

| ID | Goal | Metric (definition in [Observability](../08-operations/observability.md)) | Target | Measured by |
|----|------|-------------|--------|-------------|
| G-1 | Cut cost | Cost per resolved request vs frontier-only baseline on the same traffic | ≥ 50% lower at steady state (MODELLED) | FinOps dashboard, BM-2/BM-3 |
| G-2 | Hold quality | Judge win-rate of routed answers vs frontier on golden sets; task metric delta | Win-rate ≥ 48%; task metric within 1 point | Eval pipeline EG-1..EG-4 |
| G-3 | Meet latency SLOs | p95 TTFT / ITL per tier | See §8.1 | SLO-1..SLO-6 |
| G-4 | Limit blast radius | Max traffic share a bad model version can reach before rollback | ≤ 5% | Release controller, TC-REL-* |
| G-5 | Easy adoption | Integration effort for an OpenAI-SDK client | Base-URL + key change only | Contract tests TC-API-* |
| G-6 | Transparent spend | Share of tokens with tenant + model + feature attribution | 100% | Usage ledger reconciliation |
| G-7 | Credible claims | Savings claims backed by reproducible benchmarks | 100% of published numbers carry a BM ID | Governance review |
| G-8 | Self-improvement | Share of traffic served by self-hosted arms | 70% at phase 2, 85% at steady state (MODELLED) | Router dashboard, BM-5 |

## 4. Users and personas

| Persona | Who | Needs | Primary surfaces |
|---------|-----|-------|------------------|
| P1 App developer | Builds a product feature that calls an LLM | Drop-in OpenAI API, low latency, clear errors, streaming, structured output | `/v1/*` API, SDKs |
| P2 Tenant admin | Owns a team's AI budget and policies | Keys, quotas, budgets, per-task cost/quality policy (λ), training opt-in, routing pins | Admin API, portal |
| P3 Platform engineer / SRE | Runs the platform | Dashboards, alerts, runbooks, safe rollouts, capacity planning | Grafana, runbooks, release controller |
| P4 ML engineer | Improves models and the router | Training data, eval harness, registry, canary controls, OPE reports | Lakehouse, MLflow, eval CLI |
| P5 Security / risk officer | Approves data use and model releases | Audit trail, PII controls, model cards, approvals | Audit log, governance workflow |
| P6 FinOps analyst | Tracks spend | Cost per tenant/model/feature, forecasts, chargeback | Cost dashboard, usage exports |
| P7 Batch job owner | Runs offline jobs | Cheap, reliable bulk inference with a 24 h SLA | `/v1/files`, `/v1/batches` |

## 5. Use cases (primary)

| ID | Use case | Persona | Notes |
|----|----------|---------|-------|
| UC-1 | Send a chat completion (streaming or not) through one endpoint and get the best cost/quality answer | P1 | Core path |
| UC-2 | Request structured JSON output conforming to a schema | P1 | Guided decoding on self-hosted arms |
| UC-3 | Generate embeddings | P1 | Self-hosted embedding model |
| UC-4 | Submit a batch job of up to 50,000 requests and fetch results within 24 h | P7 | Spot GPU tier |
| UC-5 | Send feedback (thumbs, task success, edit) on a response | P1 | Feeds reward + training |
| UC-6 | Set a tenant's budget, rate limits, λ (cost weight), training opt-in and routing pins | P2 | Admin API |
| UC-7 | See cost and quality per tenant/model/task | P2, P6 | Dashboards |
| UC-8 | Train, evaluate and register a new adapter; promote via shadow and canary | P4 | Learning loop |
| UC-9 | Propose a new router policy, evaluate it offline (OPE) and roll it out | P4 | Router |
| UC-10 | Roll back a model or policy within minutes | P3 | Release controller |
| UC-11 | Investigate an incident with a trace from gateway to GPU | P3 | Observability |
| UC-12 | Produce an audit report of which model versions processed a tenant's data | P5 | Audit log |
| UC-13 | Delete a data subject's records from logs and training snapshots | P5 | DSAR flow |

## 6. Scope

### 6.1 In scope (v1, 24 weeks)

- OpenAI-compatible `/v1/chat/completions`, `/v1/embeddings`, `/v1/models`, `/v1/files`, `/v1/batches`, plus `/v1/feedback`.
- Multi-tenancy: tenants, API keys and Entra ID, quotas, budgets, cost attribution.
- Guardrails: PII redaction, prompt-injection/jailbreak detection, output safety filter, JSON-schema validation.
- Exact and semantic cache; prefix-cache-aware endpoint picking.
- Model arms: self-hosted ~8B SLM with multi-LoRA, self-hosted ~70B mid model, frontier APIs.
- Router: static rules (phase 2) then contextual bandit with propensity logging and OPE (phase 3).
- Cascade fallback on low confidence or schema violation.
- Batch tier on spot GPUs with Kueue.
- KEDA autoscaling on queue/KV signals; warm spare; scale-to-zero for cold adapters.
- Learning loop: lakehouse, LLM judge, SFT/DPO/GRPO, MLflow registry, eval gates, shadow, canary.
- Two-region active-active.
- Observability, governance, audit.

### 6.2 Out of scope (v1)

- Pre-training foundation models.
- Building a new inference engine.
- Replacing frontier models for the hardest 10 to 20% of requests.
- Prefill/decode disaggregation (phase-4 research item only).
- Diffusion/image models (documented extension, not built).
- A full end-user web portal (v1 ships admin API + Grafana; portal is v2).
- Fine-tuning on customer data without per-tenant opt-in.

### 6.3 Assumptions

- A-1: *(Production target only.)* Azure subscription with GPU quota for ND H100 v5 and an A100/L40S-class SKU in two regions. Not needed for the current build (A-6).
- A-2: Frontier API access via Azure OpenAI (and optionally another provider) with contract rates.
- A-3: Open-weight base model family with permissive licence, GQA, available at ~8B and ~70B.
- A-4: Tenants accept a default `max_tokens` per task.
- A-6: **The build runs entirely on the owner's laptop at zero cloud cost** (ADR-0016, [local deployment profile](../11-delivery/local-deployment-profile.md)): RTX 4060 8 GB, 32 GB RAM. Model arms are scaled down (Qwen2.5-1.5B `slm`, Qwen2.5-7B Q4 `mid` on CPU, MockArm `frontier`). Requirements whose verification needs cloud scale (NFR-REL-001, NFR-SCAL-002, H100-specific FR-SRV-003/004) are verified by configuration validation and local simulation, and marked as such in the traceability matrix.
- A-5: Traffic volume is high enough that GPUs stay busy (see break-even in the [cost model](cost-model.md)); below it, the platform runs as gateway + cache + router over APIs.

### 6.4 Initial workload set and production boundary

The initial build and Gate 1/2 evaluations use the three task families selected in build decision D-4: intent classification, invoice extraction (JSON), and internal-documents RAG QA. These are the first workload set, not a claim that the platform is production-ready for every task family in the v1 scope. The additional families listed in the evaluation specification are candidates for later onboarding and require their own golden sets and evidence.

The current deployment target is local-only. Passing local phase gates validates implementation and relative effects; it does not establish production-scale SLOs, security controls, availability, or unit economics. Production deployment requires the separate readiness gates in the [production-readiness plan](../11-delivery/production-readiness.md) and an explicit deployment decision.

### 6.5 Constraints

- C-1: Data residency: tenant data stays in its configured geography.
- C-2: No customer data enters training without explicit tenant opt-in (`training_opt_in = true`).
- C-3: Only `safetensors` weights are loaded; no pickled checkpoints.
- C-4: Every published savings number carries a BM ID.

## 7. Functional requirements

Priority: **M** = must (v1), **S** = should, **C** = could. Phase = roadmap phase that delivers it. Detailed behaviour lives in the linked component spec.

### 7.1 API and gateway (`GW`) — [spec](../05-components/gateway.md)

| ID | Requirement | Pri | Phase |
|----|-------------|-----|-------|
| FR-GW-001 | The gateway MUST expose `POST /v1/chat/completions` compatible with the OpenAI Chat Completions request/response schema, including `stream=true` (SSE) and `stream_options.include_usage`. | M | 1 |
| FR-GW-002 | The gateway MUST expose `POST /v1/embeddings` and `GET /v1/models`. | M | 1 |
| FR-GW-003 | The gateway MUST accept the virtual model names `auto`, `auto-fast`, `auto-quality` and concrete arm names; `auto*` delegates to the router. | M | 1 |
| FR-GW-004 | The gateway MUST authenticate every request by API key (hashed at rest) or Entra ID bearer token and resolve exactly one tenant. | M | 1 |
| FR-GW-005 | The gateway MUST accept an optional task tag (`metadata.task` or header `X-Sopi-Task`) and validate it against the tenant's task registry; unknown tags map to `general`. | M | 1 |
| FR-GW-006 | The gateway MUST assign or propagate a request ID (`X-Request-Id`) and W3C `traceparent`, and return them in response headers. | M | 1 |
| FR-GW-007 | The gateway MUST return routing transparency headers: `X-Sopi-Arm`, `X-Sopi-Model-Version`, `X-Sopi-Cache` (`hit-exact`/`hit-semantic`/`miss`/`bypass`), `X-Sopi-Cost-Usd`. | M | 1 |
| FR-GW-008 | The gateway MUST enforce per-tenant and per-key rate limits on requests/min and tokens/min, returning HTTP 429 with `Retry-After`. | M | 1 |
| FR-GW-009 | The gateway MUST enforce a per-task default and maximum `max_tokens`. | M | 1 |
| FR-GW-010 | The gateway MUST perform admission control using estimated KV footprint (prompt tokens + max_tokens) and queue or reject (HTTP 503 `capacity_exceeded`) work that would exceed the arm's admissible budget. | M | 2 |
| FR-GW-011 | The gateway MUST fall back to the next eligible arm when the chosen arm errors, times out, has an open circuit breaker or (where enabled) returns low confidence or a schema violation (cascade). | M | 2 |
| FR-GW-012 | The gateway MUST emit one `RequestEvent` and one `RoutingDecision` per request to the event bus, after redaction. | M | 1 |
| FR-GW-013 | The gateway MUST expose `POST /v1/feedback` linking feedback to a request ID. | M | 1 |
| FR-GW-014 | The gateway MUST honour client cancellation (closed stream) by aborting the upstream generation. | M | 1 |
| FR-GW-015 | The gateway SHOULD support `response_format` `json_schema` and use guided decoding on self-hosted arms. | S | 2 |
| FR-GW-016 | The gateway SHOULD support tool/function calling pass-through. | S | 2 |
| FR-GW-017 | The gateway MUST block or reject requests for a tenant whose monthly budget is exhausted, unless the tenant policy says `soft` (warn only). | M | 1 |
| FR-GW-018 | The gateway MUST keep session affinity: subsequent turns of the same conversation (`metadata.session_id`) SHOULD go to the replica that served the previous turn unless it is overloaded. | S | 3 |

### 7.2 Router (`RTR`) — [spec](../05-components/router.md)

| ID | Requirement | Pri | Phase |
|----|-------------|-----|-------|
| FR-RTR-001 | The router MUST choose one arm per request from the eligible arm set for the tenant and task. | M | 2 |
| FR-RTR-002 | The router MUST apply hard rules before any learned policy: tenant pins, data-class pins (e.g. PII-heavy/legal → pinned arm), open circuit breakers removed, quality-floor exclusions. | M | 2 |
| FR-RTR-003 | Phase 2 MUST ship a static-rule policy (task → arm table); phase 3 MUST ship a contextual bandit (LinUCB or Thompson sampling) behind the same interface. | M | 2/3 |
| FR-RTR-004 | The router MUST log for every decision: policy version, context feature vector hash and features, eligible arms, chosen arm, propensity (probability of the chosen arm), and exploration flag. | M | 2 |
| FR-RTR-005 | The reward MUST be computed as `quality − λ·cost_norm − μ·latency_penalty`, with λ and μ configurable per tenant and workload type. | M | 3 |
| FR-RTR-006 | Exploration MUST be capped per tenant (default 3%, max 5%) and MUST be zero for tenants flagged `regulated`. | M | 3 |
| FR-RTR-007 | A new router policy MUST pass offline policy evaluation (IPS, SNIPS and doubly-robust estimators) showing non-inferior quality and lower cost than the current policy before it receives traffic. | M | 3 |
| FR-RTR-008 | The router MUST keep separate policies (or at least separate feature sets and λ) per workload type: `chat`, `rag`, `extraction`, `coding_agent`, `classification`. | M | 3 |
| FR-RTR-009 | The router MUST add ≤ 10 ms p95 to request latency excluding embedding computation, and ≤ 25 ms including it. | M | 2 |
| FR-RTR-010 | The router reward MUST include the cost of cascade escalations so the policy learns to skip arms that escalate often. | M | 3 |
| FR-RTR-011 | Policy changes MUST be hot-reloadable without gateway restart, versioned, and reversible within 1 minute. | M | 2 |

### 7.3 Caching (`CCH`) — [spec](../05-components/cache.md)

| ID | Requirement | Pri | Phase |
|----|-------------|-----|-------|
| FR-CCH-001 | The platform MUST provide an exact-match cache keyed by tenant, arm-independent normalised request, and generation parameters. | M | 1 |
| FR-CCH-002 | The platform MUST provide a semantic cache using prompt embeddings with a per-task similarity threshold. | M | 1 |
| FR-CCH-003 | Caches MUST NEVER return an entry created by a different tenant. | M | 1 |
| FR-CCH-004 | The semantic cache MUST be off by default for `creative` and `personalised` tasks and for any request with `temperature > 0.3` unless the task policy enables it. | M | 1 |
| FR-CCH-005 | Cache entries MUST have a per-tenant/per-task TTL and support invalidation by tenant, task or entry ID. | M | 1 |
| FR-CCH-006 | High-risk tasks SHOULD verify semantic hits with a verifier (small model or rules) before returning them. | S | 3 |
| FR-CCH-007 | The endpoint picker MUST score replicas by prefix-cache affinity, queue depth and KV-cache use (Gateway API Inference Extension pattern). | M | 3 |
| FR-CCH-008 | Callers MAY bypass cache with `metadata.cache = "bypass"`; the response MUST report `X-Sopi-Cache: bypass`. | M | 1 |

### 7.4 Serving (`SRV`) — [spec](../05-components/serving.md)

| ID | Requirement | Pri | Phase |
|----|-------------|-----|-------|
| FR-SRV-001 | Self-hosted models MUST run on vLLM (pinned version) with prefix caching and chunked prefill enabled. | M | 2 |
| FR-SRV-002 | The SLM deployment MUST serve multiple LoRA adapters on one base model, loading adapters on demand from Blob Storage. | M | 2 |
| FR-SRV-003 | The mid model MUST run tensor-parallel within one node (TP=4 or 8); no pipeline parallel for serving. | M | 2 |
| FR-SRV-004 | Quantised variants (FP8 on H100, AWQ INT4 on A100) MUST pass the same eval gates as a new model before serving. | M | 2 |
| FR-SRV-005 | Speculative decoding MAY be enabled only on the interactive tier and only after BM-1 shows a TTFT/ITL gain. | C | 3 |
| FR-SRV-006 | Model weights MUST be loaded only from the approved registry, verified by SHA-256 against the registry record. | M | 2 |
| FR-SRV-007 | Each vLLM replica MUST expose Prometheus metrics and readiness that becomes true only after the model and CUDA graphs are loaded. | M | 2 |

### 7.5 Batch (`BAT`) — [spec](../05-components/batch.md)

| ID | Requirement | Pri | Phase |
|----|-------------|-----|-------|
| FR-BAT-001 | The platform MUST expose OpenAI-compatible `/v1/files` (purpose `batch`) and `/v1/batches` (create, retrieve, list, cancel). | M | 3 |
| FR-BAT-002 | Batch jobs MUST complete within 24 h for ≥ 99.5% of jobs (completion window `24h`). | M | 3 |
| FR-BAT-003 | Batch workers MUST checkpoint per shard so a spot eviction loses at most one shard of work. | M | 3 |
| FR-BAT-004 | Interactive workloads MUST preempt batch workloads (Kubernetes priority classes). | M | 3 |
| FR-BAT-005 | Batch usage MUST be billed at the tenant's batch rate and attributed per job. | M | 3 |
| FR-BAT-006 | Batch requests MUST pass the same guardrails as online requests. | M | 3 |

### 7.6 Autoscaling (`SCL`) — [spec](../05-components/autoscaling.md)

| ID | Requirement | Pri | Phase |
|----|-------------|-----|-------|
| FR-SCL-001 | vLLM deployments MUST scale with KEDA on queue time, waiting requests and KV-cache use, not CPU. | M | 2 |
| FR-SCL-002 | Each interactive GPU pool MUST keep one warm spare node. | M | 2 |
| FR-SCL-003 | Rarely used adapters MUST unload after an idle period; rarely used base models MAY scale to zero, with requests falling back to the next arm while warming. | S | 3 |
| FR-SCL-004 | Cold start (pod scheduled → ready) for the SLM SHOULD be ≤ 3 min with pre-staged weights. | S | 2 |

### 7.7 Guardrails (`GRD`) — [spec](../05-components/guardrails.md)

| ID | Requirement | Pri | Phase |
|----|-------------|-----|-------|
| FR-GRD-001 | Inbound PII detection MUST run on every request; PII MUST be redacted before any log, event or cache write. | M | 1 |
| FR-GRD-002 | Per tenant policy, PII in prompts sent to a model MAY be passed through, masked or blocked; default is pass-through to self-hosted arms and mask for external frontier APIs. | M | 1 |
| FR-GRD-003 | Prompt-injection and jailbreak detection MUST run on user and tool/document content; action (block/flag) is per tenant policy. | M | 1 |
| FR-GRD-004 | Outbound content-safety filtering MUST run on all responses (streaming: on rolling windows). | M | 1 |
| FR-GRD-005 | When `response_format` is `json_schema`, responses MUST validate against the schema; on failure, cascade to the next arm or return `schema_validation_failed`. | M | 2 |
| FR-GRD-006 | RAG tasks SHOULD run a groundedness check on a sample and record the score. | S | 3 |

### 7.8 Learning loop (`LRN`) — [spec](../05-components/learning-loop.md)

| ID | Requirement | Pri | Phase |
|----|-------------|-----|-------|
| FR-LRN-001 | All request, decision and feedback events MUST land in the lakehouse within 15 min (p95). | M | 1 |
| FR-LRN-002 | Only data from tenants with `training_opt_in = true` MAY enter training datasets; this MUST be enforced in the dataset builder and verified by a CI check on every snapshot. | M | 4 |
| FR-LRN-003 | An LLM judge from a different model family than the candidate MUST score a stratified sample of traffic (default 2% per task per day). | M | 3 |
| FR-LRN-004 | The judge MUST be calibrated monthly against human labels; agreement (Cohen's κ) below 0.6 blocks its use in gates. | M | 3 |
| FR-LRN-005 | Training MUST support SFT (LoRA/QLoRA), DPO, and GRPO with verifiable rewards (schema validity, SQL execution, extraction F1, unit tests). | M | 4 |
| FR-LRN-006 | Every trained artefact MUST be registered in MLflow with data snapshot hash, code commit, base model hash, hyperparameters and eval report. | M | 4 |
| FR-LRN-007 | Every training snapshot MUST pass a PII scan; any hit above threshold fails the snapshot. | M | 4 |
| FR-LRN-008 | The loop MUST run at least monthly per task family and produce a round report. | M | 4 |

### 7.9 Evaluation and release (`EVL`, `REL`) — [eval spec](../07-evals/eval-spec.md), [release spec](../05-components/release-controller.md)

| ID | Requirement | Pri | Phase |
|----|-------------|-----|-------|
| FR-EVL-001 | Each task family MUST have a versioned golden set (≥ 300 items; ≥ 1,000 for high-volume families) before any self-hosted arm serves it. | M | 1 |
| FR-EVL-002 | Every candidate (model, adapter, quantised variant, prompt template, router policy) MUST run the offline eval suite in CI. | M | 2 |
| FR-EVL-003 | A candidate MUST be non-inferior on every gate and better on at least one to be promotable. | M | 2 |
| FR-EVL-004 | Safety and jailbreak suites MUST pass with zero critical failures. | M | 2 |
| FR-REL-001 | Promotion MUST follow shadow → canary (1% → 5%) → bandit allocation, with automatic rollback on SLO burn or quality regression. | M | 4 |
| FR-REL-002 | A bad version MUST NOT exceed 5% of a task's traffic before automated rollback. | M | 4 |
| FR-REL-003 | Promotions MUST freeze when any model version burns > 25% of its monthly error budget in one day. | M | 2 |
| FR-REL-004 | Every promotion and rollback MUST write an audit record with approver identity. | M | 2 |

### 7.10 Tenancy, cost and admin (`TEN`, `CST`, `ADM`)

| ID | Requirement | Pri | Phase |
|----|-------------|-----|-------|
| FR-TEN-001 | Admins MUST be able to create, update, suspend and delete tenants, keys, quotas, budgets, task registries and policies via the Admin API. | M | 1 |
| FR-TEN-002 | Each tenant MUST have flags: `regulated`, `training_opt_in`, `data_region`, `pii_mode`, `budget_mode` (`hard`/`soft`). | M | 1 |
| FR-CST-001 | Every request MUST record input, output and cached tokens, arm, model version and computed cost (from the versioned price book). | M | 1 |
| FR-CST-002 | The platform MUST produce daily usage aggregates per tenant × task × arm and a weekly cost report per tenant. | M | 1 |
| FR-CST-003 | Self-hosted cost MUST be computed from GPU-seconds × node price, allocated by token share, and labelled as allocated. | M | 2 |
| FR-ADM-001 | All admin mutations MUST be authorised by role (RBAC) and written to the append-only audit log. | M | 1 |
| FR-ADM-002 | The audit log MUST answer "which model versions processed tenant T's data between t1 and t2". | M | 1 |
| FR-ADM-003 | The platform MUST support data-subject deletion by subject key across hot stores and lakehouse within 30 days. | M | 4 |

## 8. Non-functional requirements

### 8.1 Performance and SLOs

| ID | Tier | p95 TTFT | p95 ITL | Availability (monthly) | Quality floor |
|----|------|----------|---------|-----------------------|---------------|
| NFR-PERF-001 / SLO-1,2 | Interactive (chat, agents) | ≤ 800 ms | ≤ 50 ms | 99.9% | Judge win-rate vs frontier ≥ 48% on golden set |
| NFR-PERF-002 / SLO-3,4 | Standard API (extraction, RAG) | ≤ 1.5 s | ≤ 80 ms | 99.9% | Task metric within 1 point of frontier |
| NFR-PERF-003 / SLO-5 | Batch | n/a; job done in 24 h | n/a | 99.5% of jobs complete | Same as standard |
| NFR-PERF-004 | Gateway overhead (cache miss, excl. model time) | ≤ 40 ms p95 | | | |
| NFR-PERF-005 | Cache hit response | ≤ 60 ms p95 end-to-end | | | |

### 8.2 Other NFRs

| ID | Category | Requirement |
|----|----------|-------------|
| NFR-SCAL-001 | Scalability | Sustain 2× modelled peak-to-average with no SLO breach after warm-up; gateway scales horizontally (stateless). |
| NFR-SCAL-002 | Scalability | Support ≥ 200 tenants, ≥ 64 hot LoRA adapters per SLM replica set, ≥ 5,000 concurrent streams per region. |
| NFR-REL-001 | Reliability | Two-region active-active; loss of one region keeps ≥ 99% of interactive requests succeeding (frontier burst). *Local build: verified by a two-stack failover simulation (ADR-0016).* |
| NFR-REL-002 | Reliability | RTO 15 min, RPO 5 min for control-plane DB; RPO 1 h for lakehouse. |
| NFR-SEC-001 | Security | All traffic TLS 1.2+; private endpoints for all PaaS; no public data-plane endpoints except Front Door. |
| NFR-SEC-002 | Security | Encryption at rest with customer-managed keys (Key Vault) for Blob, PostgreSQL and lakehouse. |
| NFR-SEC-003 | Security | Workload identity for all pods; no long-lived secrets in pods or repos. |
| NFR-PRIV-001 | Privacy | No raw PII in logs, events, caches or training data (verified by automated scans). |
| NFR-PRIV-002 | Privacy | Default retention: raw prompts/responses 30 days, redacted events 13 months, aggregates 3 years (configurable per tenant down). |
| NFR-OBS-001 | Observability | 100% of requests traced end-to-end (head sampling 100% for errors, 10% for success, tail-based for slow requests). |
| NFR-OBS-002 | Observability | Every alert links to a runbook. |
| NFR-MNT-001 | Maintainability | Test coverage ≥ 85% lines on gateway, router, cache, guardrails; ≥ 70% elsewhere. |
| NFR-MNT-002 | Maintainability | All infra as code (Terraform/Bicep + Helm); no manual changes in production. |
| NFR-CMP-001 | Compatibility | OpenAI Python and Node SDKs work unmodified (contract test suite). |
| NFR-COST-001 | Cost | Platform overhead (non-GPU) ≤ $25k/month at 100B tokens/month (MODELLED). |
| NFR-AUD-001 | Auditability | Audit log is append-only, hash-chained and retained 7 years. |
| NFR-PORT-001 | Portability | The full stack MUST run locally (docker compose / kind) with CPU or one consumer GPU and mock frontier arms. *This is the primary deployment for the build (ADR-0016).* |

## 9. Release plan (summary)

| Phase | Weeks | Ships | Exit gate |
|-------|-------|-------|-----------|
| 1 Gateway + baseline | 1–4 | OpenAI API, guardrails + PII, exact + semantic cache, frontier APIs only, OTel/Prometheus, golden sets | **Gate 1:** baseline cost and quality measured |
| 2 Self-hosted serving | 5–10 | AKS GPU pools, vLLM 8B + LoRA and 70B, KEDA, static-rule router, BM-1, BM-2 | **Gate 2:** SLM non-inferior on each of the three initial task families |
| 3 Learned routing | 11–16 | Bandit router + OPE, cache-aware routing, batch tier on spot, router A/B, BM-3, BM-4 | **Gate 3:** router beats static rules at equal quality |
| 4 Learning loop | 17–24 | SFT/DPO/GRPO loop, eval gates in CI, shadow + canary, second region, BM-5 | **Gate 4:** 2 consecutive monthly RL rounds with no regression |

If Gate 2 fails for most task families, the platform remains an API gateway with router and caches; this is an accepted outcome. Full plan: [Build plan](../11-delivery/build-plan.md).

## 10. Risks

| ID | Risk | Likelihood | Impact | Mitigation | Owner |
|----|------|-----------|--------|------------|-------|
| R-1 | GPU quota/capacity unavailable in chosen regions | M | H | Request quota in week 1; frontier burst; multi-SKU node pools | Platform Lead |
| R-2 | SLM not non-inferior on enough task families | M | H | Gate 2; stay gateway-only; distillation in phase 4 | ML Lead |
| R-3 | LLM judge bias / reward hacking | M | H | Cross-family judge, monthly human calibration, verifiable rewards, length-drift monitors | ML Lead |
| R-4 | Semantic cache returns wrong answers | M | M | Per-task thresholds, off for creative, verifier, false-hit monitoring | Platform Lead |
| R-5 | PII leakage into logs/training | L | H | Redact at gateway, opt-in, snapshot PII scan, audits | Security Lead |
| R-6 | Traffic too low/spiky to keep GPUs busy | M | H | Break-even check before phase 2 purchase; reserved only for base load | FinOps |
| R-7 | vLLM version churn breaks metrics/flags | H | M | Pin version, contract test metric names, upgrade runbook | SRE Lead |
| R-8 | Router quietly degrades quality | M | H | Quality floor, OPE, sampled judge on every arm, online vs offline drift alert | ML Lead |
| R-9 | Model licence restrictions | L | H | Licence review in model intake checklist | Legal/Governance |
| R-10 | Small team operational load | H | M | Managed services where possible, runbooks, automation | Owner |

## 11. Open questions

| ID | Question | Owner | Due |
|----|----------|-------|-----|
| OQ-1 | Which base model family (licence, GQA, 8B + 70B sizes)? Candidates to be compared in BM-2 intake. | ML Lead | Phase 1 wk 3 |
| OQ-2 | Contracted frontier rates (replace $5/$15 placeholder)? | FinOps | Phase 1 wk 2 |
| OQ-3 | Which regions have ND H100 v5 quota for this subscription? | Platform Lead | Phase 1 wk 1 |
| OQ-4 | Portal in v1 or v2? (Currently v2.) | Owner | Phase 2 |
| OQ-5 | Second frontier provider in v1? | Owner | Phase 1 |

## 12. Approvals

| Role | Name | Decision | Date |
|------|------|----------|------|
| Product owner | Alok Ranjan | Pending | |
| Platform Eng Lead | | Pending | |
| ML Lead | | Pending | |
| Security Lead | | Pending | |
| SRE Lead | | Pending | |
