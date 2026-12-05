# Build Plan

| Field | Value |
|-------|-------|
| Status | Draft v0.1, **awaiting owner review before code starts** |
| Owner | Alok Ranjan |
| Last updated | 2026-12-06 |

## 1. Approach

- **Spec → contract → test → code.** Each work item starts from a requirement ID; contracts (`openapi.yaml`, `schema.sql`, event JSON Schemas) are generated into code stubs/types; tests are written from the TC catalog before or with the code.
- **Local-first.** Everything in phases 0–1 runs on a laptop (docker compose + a small open model). Azure spend starts only when a phase needs it (phase 2 GPUs), and only after Gate 1.
- **Vertical slices.** Each milestone ends with a demoable path through the system (e.g. "OpenAI SDK → gateway → mock arm → events in lakehouse → Grafana panel").
- **Phases follow the source roadmap** (24 weeks for 2–4 engineers). For a solo builder, expect roughly 1.5–2× the calendar time; scope cuts are listed per phase.

## 2. Tech stack (proposed; ADR-0009/0010/0015 pending confirmation)

| Concern | Choice | Local substitute |
|---------|--------|------------------|
| Language / framework | Python 3.12, FastAPI, Pydantic v2, httpx, uvicorn/uvloop | same |
| Packaging / tooling | `uv` workspace, ruff, mypy, pytest, hypothesis, pre-commit | same |
| Control-plane DB | Azure PostgreSQL Flexible 16, SQLAlchemy 2 + Alembic | `postgres:16` |
| Cache / limits / vectors | Azure Cache for Redis Enterprise (RediSearch) | `redis/redis-stack` |
| Event bus | Event Hubs (Kafka API), `aiokafka` | Redpanda |
| Lakehouse | ADLS Gen2 + Delta (`delta-rs` / Spark) | MinIO + `delta-rs` (`deltalake` Python) |
| Object store | Blob Storage | MinIO |
| Registry / tracking | Azure ML MLflow | `mlflow` server |
| Inference engine | vLLM (pinned digest) | vLLM CPU build or Ollama with a 0.5B–3B model; MockArm |
| Frontier | Azure OpenAI (+ optional second provider) | MockArm with frontier profile (or a real key if you choose) |
| Guardrails | Presidio, Azure AI Content Safety | Presidio + local classifier + fake Content Safety |
| Observability | OTel Collector, Managed Prometheus/Grafana, App Insights/Tempo | OTel Collector, Prometheus, Grafana, Jaeger, Loki |
| Orchestration | AKS, KEDA, Kueue, Gateway API Inference Extension, GPU Operator | docker compose; kind for k8s-specific tests |
| IaC / GitOps | Terraform, Helm, Flux | Helm on kind |
| CI | GitHub Actions | `act` optional |
| Training | TRL + PEFT on Azure ML | Tiny model LoRA on CPU/1 GPU for pipeline tests |
| Load testing | k6 (SSE), Python async harness | same |

## 3. Repository layout (monorepo)

```
LLMInference/
├── docs/                         # this specification set (source of truth)
├── services/
│   ├── gateway/                  # FastAPI data plane (pipeline stages, arm clients)
│   ├── admin-api/                # control plane API + Alembic migrations
│   ├── batch/                    # files/batches API, scheduler, workers
│   ├── release-controller/
│   ├── judge-worker/
│   └── embedder/
├── packages/
│   ├── sopi-core/                # shared models (generated from openapi + event schemas), config, telemetry
│   ├── sopi-router/              # router library (rules, policies, OPE)
│   ├── sopi-guardrails/          # detectors and policy resolution
│   ├── sopi-cache/               # exact + semantic cache
│   └── sopi-cost/                # price book, cost calc
├── pipelines/                    # lakehouse jobs (bronze→silver→gold), dataset builder, snapshots
├── training/                     # SFT/DPO/GRPO recipes, AML job specs
├── evals/                        # eval runner, rubrics, golden-set tooling (golden data in blob, not git)
├── bench/                        # BM-1..BM-5 harnesses, configs, results manifests
├── mocks/                        # MockArm, MockJudge, fake Content Safety
├── schemas/                      # event JSON Schemas (generated), schema.sql copy check
├── deploy/
│   ├── compose/                  # local stack
│   ├── charts/                   # Helm charts per service
│   ├── envs/{dev,staging,prod}/  # Flux kustomizations / values
│   ├── dashboards/               # Grafana JSON
│   └── alerts/                   # Prometheus rules
├── infra/terraform/              # Azure resources per environment
├── tests/                        # cross-service integration, e2e, sdk-compat, chaos
├── .github/workflows/
└── CODEOWNERS
```

## 4. Phase plan

### Phase 0 — Foundations (weeks 0–1)

| Item | Output | Req / TC |
|------|--------|----------|
| Repo scaffolding, uv workspace, pre-commit, CI skeleton (lint, type, unit, contract) | Green CI on empty services | NFR-MNT-001/002 |
| Docs CI: markdown lint, link check, Spectral lint of openapi, SQL parse, traceability checker | Docs gate in CI | Governance §5 |
| Local stack compose (Postgres, Redis Stack, Redpanda, MinIO, MLflow, OTel, Prometheus, Grafana, Jaeger) | `make up` | NFR-PORT-001 |
| MockArm server (OpenAI-compatible, latency/failure injection) | `mocks/arm` | Test strategy §5 |
| Code generation from contracts (Pydantic models from openapi + event schemas) | `sopi-core` | TC-API-001, TC-DAT-002 |
| Alembic baseline from `schema.sql` + schema-diff test | Migrations | TC-DAT-001 |

### Phase 1 — Gateway + baseline (weeks 1–4) → Gate 1

| Milestone | Scope | Key TCs |
|-----------|-------|---------|
| M1.1 Thin slice | Chat completions (non-stream + SSE), API-key auth, tenants/keys via Admin API, one arm (MockArm/frontier), request IDs, OTel traces | TC-GW-001/002/008/014, TC-API-002 |
| M1.2 Limits & cost | Task registry, max_tokens policy, RPM/TPM/concurrency limiter, price book, cost calc, budgets, usage events | TC-GW-015..018/030..032, TC-CST-001/002 |
| M1.3 Guardrails | Presidio PII (redact before persistence, mask_external), injection + content safety (fake locally, Azure in dev), guardrail events | TC-GRD-001..008/013 |
| M1.4 Caches | Exact + semantic cache with tenant isolation, eligibility, invalidation; embedder service | TC-CCH-001..012/017 |
| M1.5 Events & lakehouse | Event producer, bronze/silver tables, data quality checks, usage_daily job | TC-GW-026, TC-DAT-002..004, TC-CST-004 |
| M1.6 Observability | Metrics catalog, dashboards (overview, gateway, cache, FinOps), alert rules with runbooks | TC-OBS-001..006 |
| M1.7 Golden sets + eval runner v0 | 3+ task families with ≥ 300 items; baseline evals of frontier arm; reports | FR-EVL-001, EG-1 harness |
| **Gate 1** | Baseline cost and quality measured on frontier-only traffic (pilot or synthetic replay); dashboards live | Test summary report |

Solo scope cut if needed: Entra auth (API keys only), Node SDK tests, multilingual embedder.

### Phase 2 — Self-hosted serving (weeks 5–10) → Gate 2

| Milestone | Scope | Key TCs |
|-----------|-------|---------|
| M2.1 Azure foundation | Terraform: VNet, private AKS, PG, Redis, Event Hubs, Storage, Key Vault, ACR, Monitor; Flux; dev environment | TC-SEC-003..005 |
| M2.2 vLLM SLM | GPU node pool, GPU Operator, vLLM chart with weights verification, multi-LoRA, readiness | TC-SRV-001..006 |
| M2.3 vLLM mid (70B) | H100 pool, TP=4/8, FP8 | TC-SRV-* |
| M2.4 Autoscaling | KEDA ScaledObjects on queue/KV, warm spare, admission control | TC-SCL-001..005, TC-GW-019 |
| M2.5 Static router + cascade | Router library (rules + static policy + logging with propensities, 2% exploration), circuit breakers, cascade | TC-RTR-001..014, TC-GW-020..025 |
| M2.6 Eval gates in CI | EG-1..EG-6 automation, quantised variants, release freezes, manual promotion with audit | TC-EVL-*, TC-REL-001/006/007 |
| M2.7 BM-1 and BM-2 | Serving configs; Pareto per family; static routing table from BM-2 | Perf plan §4 |
| **Gate 2** | SLM non-inferior on ≥ 3 task families (EG-1/EG-2) | Eval reports |

Decision point: if Gate 2 fails for most families, stop GPU spend and continue as gateway + router over APIs (ADR-0002).

### Phase 3 — Learned routing (weeks 11–16) → Gate 3

| Milestone | Scope | Key TCs |
|-----------|-------|---------|
| M3.1 Rewards & judge | Judge worker, rubrics, sampling, human review queue, reward derivation, `router_ope_dataset` | TC-LRN-007/008, TC-RTR-014/015 |
| M3.2 Bandit + OPE | LinUCB, nearline updater, IPS/SNIPS/DR, promotion rule, hot reload, kill switch | TC-RTR-016..033 |
| M3.3 Cache-aware routing | Gateway API Inference Extension EPP, prefix/LoRA affinity, session affinity, verifier, false-hit monitor | TC-CCH-013..016, TC-GW-033 |
| M3.4 Batch tier | Files/batches API, Kueue, spot workers, checkpoints, billing | TC-BAT-001..010 |
| M3.5 Router A/B, BM-3, BM-4 | Online A/B vs static; cache threshold sweep | Perf plan §4 |
| **Gate 3** | Router beats static rules at equal quality (BM-3 CI) | A/B report |

### Phase 4 — Learning loop (weeks 17–24) → Gate 4

| Milestone | Scope | Key TCs |
|-----------|-------|---------|
| M4.1 Dataset builder & snapshots | Opt-in, PII scan, DSAR, dedupe, decontamination, manifests | TC-LRN-001..004 |
| M4.2 Training recipes | SFT, DPO, GRPO on Azure ML; MLflow registration; model cards | TC-LRN-005/006 |
| M4.3 Release controller | Shadow, canary 1% → 5%, auto-rollback, approvals by tier | TC-REL-002..005 |
| M4.4 Second region | Active-active, Front Door, DR drills | TC-DR-001..005 |
| M4.5 DSAR & governance automation | Deletion flow, audit reports, evidence collection | TC-ADM-004/005 |
| M4.6 BM-5 & write-up | Two monthly rounds, published benchmark report | Perf plan §4 |
| **Gate 4** | 2 consecutive monthly rounds with no regression | Round reports |

## 5. Environments and cost control during the build

| Phase | Azure footprint | Indicative monthly spend (MODELLED, verify against Azure pricing calculator) |
|-------|-----------------|------------------------------------------------------------------------------|
| 0–1 | None required (optional: Azure OpenAI pay-as-you-go + Content Safety) | API usage only |
| 2 | dev: small AKS, 1 spot A100/L40S node scheduled only during work hours; H100 only for BM-1/BM-2 runs (hours, not months) | Dominated by GPU hours; set an Azure budget alert before provisioning |
| 3–4 | dev + staging; spot for batch/training | Same pattern; no reserved instances until production traffic justifies it (cost model break-even) |

Guardrails for spend: Azure budgets with alerts at 50/80/100%, auto-shutdown schedules for GPU node pools in dev, `terraform destroy` scripts per benchmark environment.

## 6. Workstream sequencing and critical path

Critical path: contracts → gateway thin slice → events/lakehouse → golden sets → (GPU quota request, week 1!) → vLLM serving → BM-2 → Gate 2 → judge/rewards → bandit → learning loop. Request Azure GPU quota in week 1 (R-1); it can take weeks.

## 7. Definition of Ready and Done

**Ready** (work item): linked requirement ID(s); acceptance criteria and TC IDs known; contract changes (if any) merged first; dependencies available locally.

**Done** (PR):
1. PR title references requirement(s); description lists TCs implemented.
2. Tests for each acceptance criterion pass (unit/component/contract as applicable); coverage thresholds met.
3. Contracts unchanged or updated in the same PR with a CR if `Approved`.
4. Telemetry added: metrics/spans named in the spec; dashboards/alerts updated if new.
5. Security checklist: no secrets, input validation, authz checks, no PII in logs.
6. Docs updated (component spec, runbook if operational behaviour changed).
7. Traceability matrix updated (CI check passes).

## 8. Decisions needed from the owner before coding

| # | Decision | Recommendation |
|---|----------|----------------|
| D-1 | Service language (ADR-0009) | Python 3.12 + FastAPI throughout; revisit gateway hot path only if NFR-PERF-004 fails |
| D-2 | Build mode | Local-first: phases 0–1 entirely on laptop with mocks + small open model; Azure from phase 2 |
| D-3 | Frontier arm during phase 1 | Azure OpenAI pay-as-you-go if you have access; otherwise MockArm + any OpenAI-compatible key |
| D-4 | Initial task families for golden sets | Start with 3: intent classification, invoice extraction (JSON), internal-docs RAG QA |
| D-5 | Scope for a solo build | Keep all four phases, but treat second region (M4.4) and Entra auth as stretch |
