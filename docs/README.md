# Self-Optimizing LLM Inference Platform: Specification Set

**Codename:** `sopi` (Self-Optimizing Platform for Inference)
**Owner:** Alok Ranjan (Product + Tech Lead)
**Status:** Draft v0.3 for review (production-readiness gates and initial workload scope clarified 2026-12-06)
**Last updated:** 2026-12-06
**Source design:** [Self-Optimizing LLM Inference Platform on Azure AKS + vLLM](https://claude.ai/artifact/BF3gLG2z9qEvxN9m14fqJQ) (design doc, 2026-12-03)

This folder is the single source of truth for the platform. We build it **spec-first**: no code merges unless it implements, tests or changes a numbered requirement in these documents. When code and spec disagree, the spec wins until a change request updates it.

> **Deployment target.** The build runs **only on the owner's laptop at zero cloud cost** ([ADR-0016](02-architecture/adr/0016-local-only-deployment-target.md), [local deployment profile](11-delivery/local-deployment-profile.md)). Azure content in these docs is the documented future production target: IaC is written and validated, never applied.

> **Numbers policy.** Every cost, savings, throughput and hit-rate figure in this set is **MODELLED** unless it carries a benchmark ID (`BM-n`) and a run date. Do not quote a modelled figure as measured. See [Cost model](01-product/cost-model.md).

---

## 1. Document map

| # | Area | Document | What it answers |
|---|------|----------|-----------------|
| 01 | Product | [PRD](01-product/PRD.md) | Why, for whom, what, success metrics, scope, requirements (FR/NFR) |
| 01 | Product | [Cost model](01-product/cost-model.md) | Modelled economics, assumptions, sensitivity, break-even |
| 01 | Product | [Traceability matrix](01-product/traceability-matrix.md) | Requirement → design → test → eval → metric |
| 02 | Architecture | [Architecture](02-architecture/architecture.md) | C4 context/container/component, request + learning paths, deployment |
| 02 | Architecture | [C4 diagrams](02-architecture/c4/README.md) | Interactive C1–C4 diagrams (context, containers, gateway components, code) |
| 02 | Architecture | [ADRs](02-architecture/adr/README.md) | Every significant decision, its alternatives and its revisit trigger |
| 03 | Data | [Data model](03-data/data-model.md) | PostgreSQL control plane, Redis keyspace, lakehouse, Blob, MLflow, retention |
| 03 | Data | [Event schemas](03-data/event-schemas.md) | Request, decision, feedback, judge, usage events (versioned) |
| 03 | Data | [schema.sql](03-data/schema.sql) | Reference DDL for the control-plane database |
| 04 | API | [API specification](04-api/api-spec.md) | Public OpenAI-compatible API, extensions, admin API, errors, limits |
| 04 | API | [openapi.yaml](04-api/openapi.yaml) | Machine-readable contract (source for contract tests) |
| 05 | Components | [Component specs](05-components/README.md) | One spec per service: gateway, router, cache, serving, batch, autoscaling, guardrails, learning loop, release controller |
| 06 | Testing | [Test strategy](06-testing/test-strategy.md) | Levels, tools, environments, entry/exit criteria, quality gates |
| 06 | Testing | [Test cases](06-testing/test-cases.md) | Numbered test case catalog mapped to requirements |
| 06 | Testing | [Performance and benchmark plan](06-testing/performance-benchmark-plan.md) | Load, soak, stress, BM-1..BM-5 protocols |
| 07 | Evals | [Evaluation specification](07-evals/eval-spec.md) | Golden sets, metrics, judges, gates, statistics, online evals |
| 08 | Operations | [Observability](08-operations/observability.md) | SLIs/SLOs, metrics catalog, traces, logs, dashboards, alerts |
| 08 | Operations | [Runbooks](08-operations/runbooks.md) | On-call procedures for every paging alert |
| 08 | Operations | [Reliability and DR](08-operations/reliability-dr.md) | Failure modes, multi-region, backup/restore, RTO/RPO, chaos |
| 09 | Security | [Security and privacy](09-security/security-privacy.md) | Threat model (STRIDE + OWASP LLM Top 10), controls, PII, keys, supply chain |
| 09 | Security | [Responsible AI](09-security/responsible-ai.md) | Harms, safety evals, transparency, human oversight |
| 10 | Governance | [Governance framework](10-governance/governance.md) | Roles/RACI, decision rights, change control, model risk management, compliance mapping |
| 10 | Governance | [Templates](10-governance/templates/) | ADR, model card, eval report, change request, postmortem, data sheet |
| 11 | Delivery | [Build plan](11-delivery/build-plan.md) | Phases, milestones, repo layout, tech stack, Definition of Done |
| 11 | Delivery | [Local deployment profile](11-delivery/local-deployment-profile.md) | Zero-cost laptop setup: what runs where, arm mapping, VRAM budget, fidelity vs production |
| 11 | Delivery | [Production readiness](11-delivery/production-readiness.md) | Workload scope, evidence gates, and conditions before a production pilot or scale-up |
| -- | Reference | [Glossary](glossary.md) | Terms and abbreviations |

## 2. How spec-driven development works here

1. **Spec before code.** Every piece of work starts from a requirement ID (`FR-…`, `NFR-…`). If no requirement exists, write or amend one first (via a PR to `docs/`).
2. **Tests come from the spec.** Each requirement lists its acceptance criteria. Each criterion maps to at least one test case (`TC-…`) or eval gate (`EG-…`) in the [traceability matrix](01-product/traceability-matrix.md).
3. **Contracts are generated, not hand-copied.** `04-api/openapi.yaml` and `03-data/schema.sql` are the contracts. Server stubs, client SDK types, migration baselines and contract tests derive from them. A CI check fails the build when implementation and contract drift.
4. **Decisions are recorded.** Any choice that is expensive to reverse gets an ADR before implementation.
5. **Definition of Done** (per PR): requirement referenced in the PR title, tests for every acceptance criterion pass, docs updated in the same PR, observability added (metrics/trace spans named in the spec), security checklist ticked. See [Build plan §7](11-delivery/build-plan.md#7-definition-of-ready-and-done).

## 3. ID conventions

| Prefix | Meaning | Example | Defined in |
|--------|---------|---------|------------|
| `G-n` | Business goal | `G-1` | PRD §3 |
| `FR-<AREA>-nnn` | Functional requirement | `FR-RTR-004` | PRD §7 and component specs |
| `NFR-<AREA>-nnn` | Non-functional requirement | `NFR-PERF-001` | PRD §8 |
| `ADR-nnnn` | Architecture decision | `ADR-0003` | `02-architecture/adr/` |
| `TC-<AREA>-nnn` | Test case | `TC-GW-012` | Test cases |
| `EG-n` | Eval gate | `EG-3` | Eval spec |
| `BM-n` | Benchmark experiment | `BM-1` | Performance plan |
| `SLO-n` | Service level objective | `SLO-2` | Observability |
| `ALR-<AREA>-nn` | Alert | `ALR-SRV-03` | Observability |
| `RB-nn` | Runbook | `RB-04` | Runbooks |
| `TM-nn` | Threat | `TM-07` | Security |
| `CR-nnnn` | Change request | `CR-0001` | Governance |

Area codes: `GW` gateway, `RTR` router, `CCH` cache, `SRV` serving, `BAT` batch, `SCL` autoscaling, `GRD` guardrails, `LRN` learning loop, `EVL` evaluation, `REL` release, `TEN` tenancy, `CST` cost, `OBS` observability, `SEC` security, `DAT` data, `ADM` admin.

## 4. Document control

| Field | Rule |
|-------|------|
| Status values | `Draft` → `In review` → `Approved` → `Superseded` |
| Versioning | Semantic per document: minor for clarifications, major for a changed requirement or contract |
| Approval | Documents move to `Approved` after review by the roles named in [Governance §3](10-governance/governance.md#3-roles-and-raci) |
| Change | After `Approved`, changes go through a change request (`CR-nnnn`) and the PR must link it |
| Review cadence | PRD and architecture quarterly; security and governance every 6 months or after any SEV-1 |
| Language | RFC 2119 keywords: **MUST**, **SHOULD**, **MAY** carry their RFC 2119 meaning |
