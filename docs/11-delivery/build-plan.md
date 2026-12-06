# Build Plan

| Field | Value |
|-------|-------|
| Status | Draft v0.3. Decisions D-1..D-5 confirmed by the owner 2026-12-06; phase 0 started |
| Deployment target | **Local-only, zero cost** ([ADR-0016](../02-architecture/adr/0016-local-only-deployment-target.md), [local profile](local-deployment-profile.md)). Azure is specified and validated, not deployed. |
| Owner | Alok Ranjan |
| Last updated | 2026-12-06 |

## 1. Approach

- **Spec → contract → test → code.** Each work item starts from a requirement ID; contracts (`openapi.yaml`, `schema.sql`, event JSON Schemas) are generated into code stubs/types; tests are written from the TC catalog before or with the code.
- **Local-only.** Every phase runs on the owner's laptop (RTX 4060 8 GB, 32 GB RAM): docker compose for stateful services, kind for Kubernetes behaviour, vLLM on the GPU for the `slm` arm, Ollama on the CPU for the `mid` arm and judge, MockArm for `frontier`. Azure IaC is written and validated in CI but never applied.
- **Vertical slices.** Each milestone ends with a demoable path through the system (e.g. "OpenAI SDK → gateway → mock arm → events in lakehouse → Grafana panel").
- **Phases follow the source roadmap** (24 weeks for 2–4 engineers). For a solo builder, expect roughly 1.5–2× the calendar time; scope cuts are listed per phase.
- **Production boundary.** Passing any local phase gate is not production approval. A production pilot or scale-up requires the evidence and sign-offs in the [production-readiness plan](production-readiness.md). The current zero-cloud-cost decision remains in force unless explicitly superseded.

## 2. Tech stack (ADR-0009 accepted; ADR-0010/0015 apply to the production target)

| Concern | Choice | Local substitute |
|---------|--------|------------------|
| Language / framework | Python 3.12, FastAPI, Pydantic v2, httpx, uvicorn/uvloop | same |
| Packaging / tooling | Pinned `requirements.txt` / `requirements-dev.txt` (compiled by `uv pip compile` from `requirements/*.in`), ruff, mypy, pytest, hypothesis, pre-commit | same |
| Control-plane DB | Azure PostgreSQL Flexible 16, SQLAlchemy 2 + Alembic | `postgres:16` |
| Cache / limits / vectors | Azure Cache for Redis Enterprise (RediSearch) | `redis:8.2` (built-in Query Engine) |
| Event bus | Event Hubs (Kafka API), `aiokafka` | Redpanda |
| Lakehouse | ADLS Gen2 + Delta (`delta-rs` / Spark) | SeaweedFS (S3) + `delta-rs` (`deltalake` Python) |
| Object store | Blob Storage | SeaweedFS (S3) |
| Registry / tracking | Azure ML MLflow | `mlflow` server |
| Inference engine | vLLM (pinned digest) | vLLM on RTX 4060 (Qwen2.5-1.5B + LoRA); Ollama on CPU (`qwen3.5:9b`); MockArm |
| Frontier | Azure OpenAI (+ optional second provider) | MockArm with frontier profile (or a real key if you choose) |
| Guardrails | Presidio, Azure AI Content Safety | Presidio + local classifier + fake Content Safety |
| Observability | OTel Collector, Managed Prometheus/Grafana, App Insights/Tempo | OTel Collector, Prometheus, Grafana, Jaeger, Loki |
| Orchestration | AKS, KEDA, Kueue, Gateway API Inference Extension, GPU Operator | docker compose; kind for k8s-specific tests |
| IaC / GitOps | Terraform, Helm, Flux | Helm on kind |
| CI | GitHub Actions | `act` optional |
| Training | TRL + PEFT on Azure ML | QLoRA SFT/DPO on Qwen2.5-0.5B/1.5B and GRPO on 0.5B, on the RTX 4060 |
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
| Local stack compose (Postgres, Redis 8, Redpanda, SeaweedFS (S3), MLflow, OTel, Prometheus, Grafana, Jaeger) | `make up` | NFR-PORT-001 |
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
| M1.7 Golden sets + eval runner v0 | The three D-4 task families, each with ≥ 300 items; baseline evals of frontier arm; reports | FR-EVL-001, EG-1 harness |
| **Gate 1** | Baseline cost and quality measured for all three initial families on frontier-only traffic (synthetic replay locally); dashboards live | Test summary report |

Solo scope cut if needed: Entra auth (API keys only), Node SDK tests, multilingual embedder.

### Phase 2 — Self-hosted serving (weeks 5–10) → Gate 2

| Milestone | Scope | Key TCs |
|-----------|-------|---------|
| M2.1 Local cluster + Azure IaC (not applied) | kind cluster, Helm charts, KEDA, Kueue, Flux layout; Terraform for VNet, private AKS, PG, Redis, Event Hubs, Storage, Key Vault, ACR, Monitor, validated in CI (`terraform validate`, tflint, checkov) but not applied | TC-SEC-004/005 (config-level) |
| M2.2 vLLM SLM | vLLM container on the RTX 4060 (Qwen2.5-1.5B), weights verification, multi-LoRA, readiness; Helm chart for AKS validated only | TC-SRV-001..006 |
| M2.3 Mid arm | Ollama `qwen3.5:9b` on CPU behind the same `ArmClient`; profile B (7B AWQ on GPU) for benchmarks; 70B/H100 chart validated only | TC-SRV-008 (config), TC-GW-020..025 |
| M2.4 Autoscaling | KEDA ScaledObjects on queue/KV over MockArm replicas in kind, warm-spare placeholder, admission control | TC-SCL-001..004, TC-GW-019 |
| M2.5 Static router + cascade | Router library (rules + static policy + logging with propensities, 2% exploration), circuit breakers, cascade | TC-RTR-001..014, TC-GW-020..025 |
| M2.6 Eval gates in CI | EG-1..EG-6 automation, quantised variants, release freezes, manual promotion with audit | TC-EVL-*, TC-REL-001/006/007 |
| M2.7 BM-1 and BM-2 (LOCAL-MEASURED) | Serving configs on the RTX 4060; Pareto per family across slm / mid / frontier-mock; static routing table from BM-2 | Perf plan §4 |
| **Gate 2** | SLM non-inferior on each of the three initial families (EG-1/EG-2); local results are labelled `LOCAL-MEASURED` and do not certify production hardware | Eval reports |

Decision point: if Gate 2 fails for most families, stop GPU spend and continue as gateway + router over APIs (ADR-0002).

### Phase 3 — Learned routing (weeks 11–16) → Gate 3

| Milestone | Scope | Key TCs |
|-----------|-------|---------|
| M3.1 Rewards & judge | Judge worker, rubrics, sampling, human review queue, reward derivation, `router_ope_dataset` | TC-LRN-007/008, TC-RTR-014/015 |
| M3.2 Bandit + OPE | LinUCB, nearline updater, IPS/SNIPS/DR, promotion rule, hot reload, kill switch | TC-RTR-016..033 |
| M3.3 Cache-aware routing | Gateway API Inference Extension EPP, prefix/LoRA affinity, session affinity, verifier, false-hit monitor | TC-CCH-013..016, TC-GW-033 |
| M3.4 Batch tier | Files/batches API, Kueue in kind, workers with checkpoints (eviction simulated by pod kill), billing | TC-BAT-001..010 |
| M3.5 Router A/B, BM-3, BM-4 | Online A/B vs static; cache threshold sweep | Perf plan §4 |
| **Gate 3** | Router beats static rules at equal quality (BM-3 CI) | A/B report |

### Phase 4 — Learning loop (weeks 17–24) → Gate 4

| Milestone | Scope | Key TCs |
|-----------|-------|---------|
| M4.1 Dataset builder & snapshots | Opt-in, PII scan, DSAR, dedupe, decontamination, manifests | TC-LRN-001..004 |
| M4.2 Training recipes | SFT, DPO (QLoRA, 0.5B/1.5B) and GRPO (0.5B) on the RTX 4060; MLflow registration; model cards; Azure ML job specs validated only | TC-LRN-005/006 |
| M4.3 Release controller | Shadow, canary 1% → 5%, auto-rollback, approvals by tier | TC-REL-002..005 |
| M4.4 Two-region simulation | Two local gateway stacks behind an Envoy failover proxy; PG backup/restore drill; Front Door config validated only | TC-DR-001 (simulated), TC-DR-002, TC-DR-004/005 |
| M4.5 DSAR & governance automation | Deletion flow, audit reports, evidence collection | TC-ADM-004/005 |
| M4.6 BM-5 & write-up | Two monthly rounds, published benchmark report | Perf plan §4 |
| **Gate 4** | 2 consecutive monthly rounds with no regression | Round reports |

## 5. Environments and cost control during the build

| Phase | Where it runs | Cloud spend |
|-------|---------------|-------------|
| 0–4 | Laptop only: docker compose + kind + vLLM (GPU) + Ollama (CPU) | $0 |
| Optional later | Azure `dev` from the existing Terraform, only if the owner decides to (needs a GPU quota request) | Capped by the `sopi-monthly-50` budget alert |

Details, VRAM budget and fidelity of each local substitute: [local deployment profile](local-deployment-profile.md). Production evidence requirements and go/no-go gates: [production-readiness plan](production-readiness.md).

## 6. Workstream sequencing and critical path

Critical path: contracts → gateway thin slice → events/lakehouse → golden sets → vLLM serving on the laptop GPU → BM-2 → Gate 2 → judge/rewards → bandit → learning loop. No cloud dependency is on the critical path.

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

## 8. Owner decisions

| # | Decision | Status / recommendation |
|---|----------|-------------------------|
| D-1 | Service language (ADR-0009) | **Decided 2026-12-06:** Python 3.12 + FastAPI throughout; revisit the gateway hot path only if NFR-PERF-004 fails |
| D-2 | Build mode | **Decided 2026-12-06: local-only, zero cost** (ADR-0016) |
| D-3 | Frontier arm | **Decided 2026-12-06:** MockArm "frontier" profile; a real API key can be plugged in later |
| D-4 | Initial task families for golden sets | **Decided 2026-12-06:** intent classification, invoice extraction (JSON), internal-docs RAG QA |
| D-5 | Scope for a solo build | **Decided 2026-12-06:** all four phases; two-region simulation and Entra-style token auth as stretch |
