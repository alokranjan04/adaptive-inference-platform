# Production Readiness and 2027 Direction

| Field | Value |
|-------|-------|
| Status | Draft — readiness criteria, not production approval |
| Owner | Product Owner + Platform Eng Lead |
| Applies to | Production pilot and subsequent scale-up |
| Last updated | 2026-12-06 |

This plan converts the production-readiness review into evidence gates. It does not change the local-only deployment decision in [ADR-0016](../02-architecture/adr/0016-local-only-deployment-target.md), approve Azure spend, or claim that the current implementation is production-ready. Any production deployment requires an explicit owner decision and the applicable governance approvals.

## 1. Readiness principles

1. **Prove one workload before broadening scope.** The initial evaluation families are `classification.intent`, `extraction.invoice`, and `rag.qa_internal_docs` (build decision D-4). The production pilot must confirm these against real intended use; it must not imply quality for untested families.
2. **Local evidence is implementation evidence.** Laptop and mock-based tests validate code paths and relative effects. They do not prove production GPU capacity, cloud availability, cloud security posture, multi-region recovery, or business-case economics.
3. **Targets are not results.** Every production performance, quality, availability, privacy, and cost claim must link to dated test/evaluation evidence for the tested configuration and workload.
4. **No production exposure before controls are operational.** Passing unit or configuration checks alone is insufficient for customer traffic or sensitive data.
5. **Do not expand scope to signal ambition.** Multimodal inference, platform-managed tool execution, and additional task families require a separate demand-backed decision, threat review, and measurable acceptance criteria.

## 2. Readiness gaps to close

| Area | Required decision or evidence | Minimum closure evidence |
|------|-------------------------------|--------------------------|
| Workload definition | Confirm the first pilot's task families, traffic mix, context/output distributions, peak concurrency, arrival bursts, data classification, quality floor, and task-specific definition of a successful/resolved request with intended users. | Versioned workload profile and approved golden sets; all three initial families represented; success denominator and verifier/feedback source documented. |
| Architecture decisions | Resolve production-target decisions still marked Proposed, including [ADR-0010](../02-architecture/adr/0010-iac-terraform-gitops-flux.md) and [ADR-0015](../02-architecture/adr/0015-event-bus-event-hubs.md). Revisit ADR-0016 before any cloud deployment. | Accepted/superseding ADRs; deployment, budget, regions, GPU quota, and rollback plan approved. |
| Event durability and billing | Define behavior during event-bus outages, gateway restarts, duplicate delivery, replay, and partial completion. Ensure usage accounting can be reconciled with provider invoices and self-hosted allocation. | Failure-injection evidence that events survive the agreed outage window, deduplicate on replay, and reconcile request/token/cost totals; documented loss and recovery limits. |
| Streaming safety | Specify how outbound safety checks bound exposure before content reaches a client; already-delivered tokens cannot be recalled. Define buffering/abort behavior, partial-response semantics, and failure policy when safety services are unavailable. | Approved behavior in API/component specs; tests for harmful content split across chunks, detector timeout, cancellation, and client-visible partial output. |
| Capacity and quality | Validate admission control, queueing, KV use, model/adapter fit, routing, cascade, and quality floors under representative production load. | Production-class BM-1/BM-2 and load/soak results, including goodput at SLO, confidence intervals, failure modes, and per-family quality reports. |
| Learned routing | Demonstrate calibrated reward inputs, valid propensities, adequate effective sample size, no tenant-floor violations, and a safe static-policy fallback. | Offline OPE report and controlled online comparison against static routing; documented kill-switch and rollback drill. |
| Security and privacy | Implement—not only document—tenant isolation, key lifecycle, least privilege, secret management, deletion/opt-in enforcement, retention, private networking, image provenance, and logging controls. | Threat-model review, automated security/privacy test results, dependency/image evidence, access review, and an independent penetration test before sensitive customer data. Legal/DPO review and provider agreements must be complete for the pilot's data and regions. |
| Reliability and operations | Define pilot SLOs and ownership, complete production runbooks, alert routing, incident communications, escalation, backups, restore, and capacity/provider-outage procedures. | Named on-call and incident roles; alerts tested; runbooks exercised; measured restore/failover results against approved RTO/RPO. |
| Economics | Replace modelled inputs with actual serving goodput, cloud invoices, provider rates, cache performance, and quality-adjusted successful-request counts. | Dated benchmark and FinOps report showing cost per successful request by task/arm, assumptions, confidence/variance, and comparison to the approved baseline. |

The [traceability matrix](../01-product/traceability-matrix.md) and [test catalog](../06-testing/test-cases.md) track deterministic checks. The production evidence package must additionally include run reports, approvals, and operational drill records; a test ID alone is not evidence that a control has passed.

## 3. Go/no-go gates

| Gate | Purpose | Go criteria | Decision |
|------|---------|-------------|----------|
| **R0 — Scope and design** | Establish what the pilot will prove. | Workload profile and golden sets approved; initial three-family scope reconciled; proposed architecture decisions resolved; production budget, region, GPU capacity, data classification, and rollback approved. | Product Owner with Platform, ML, Security, SRE, and FinOps leads. |
| **R1 — Local vertical slice** | Prove the end-to-end implementation path without cloud claims. | Authenticated tenant request traverses guardrails, cache policy, routing/arm, response handling, usage accounting, durable event path, and telemetry; focused tests pass; no unresolved critical isolation or data-handling defects. | Phase Gate Review. |
| **R2 — Production evidence** | Validate the actual target deployment. | Production-class tests meet the approved per-workload SLOs and quality floors; cost is measured; security review passes; event recovery, backups, restore, and the agreed failover mode are exercised; dashboards and runbooks are operational. | Required before any customer production traffic. |
| **R3 — Limited pilot** | Safely expose a bounded cohort. | Explicit tenant/data consent and limits; shadow/canary and automated rollback work; incident owner is available; live SLO/error budgets, spend limits, quality monitoring, and customer communication are active. | Pilot approval per governance and contract. |
| **R4 — Scale-up** | Prove the advertised scale and resilience. | Sustained representative peak and burst tests meet SLOs; multi-region requirement (if advertised) passes an actual regional failover drill; tenant isolation, spend attribution, and capacity are validated at target scale; economics remain within the approved envelope. | Separate scale approval; no extrapolation from local simulation. |

Failure at a gate means stop, reduce scope, or remediate and repeat the gate. A local phase gate cannot substitute for R2–R4.

## 4. Required production evidence package

Before R2 approval, maintain a versioned package containing:

- Workload profile, data classification, tenant/pilot scope, and SLO definitions.
- Deployment manifest: source commit, image digests/SBOM, model and adapter hashes, serving flags, region, GPU SKU, and infrastructure version.
- Benchmark manifests and raw/aggregated results with run date, repetitions, warm-up, confidence intervals, goodput, and failure conditions.
- Per-family golden-set and safety-evaluation reports, judge calibration evidence, and release-gate results.
- Usage/billing reconciliation, actual provider/cloud rates, and cost per successful request.
- Threat-model review, security/privacy scan results, penetration-test remediation, access review, and data-processing/provider approvals.
- Alert/runbook links, on-call assignment, incident and customer communication plan, backup/restore and failover drill records.
- Signed go/no-go decision, explicit exceptions with expiry, and rollback/stop criteria.

## 5. 2027 product direction

The credible path to a demanding inference platform is to excel first at **quality-adjusted cost and latency for the agreed enterprise workloads**. Track performance by task family and slice; report cost per resolved/successful request rather than raw tokens alone; publish only claims tied to reproducible runs.

Broader capabilities—including multimodal serving, platform-executed tools, more task families, and additional regions—are roadmap choices, not implicit requirements for the first pilot. Each addition must state its customer need, isolation and safety implications, capacity/cost impact, and acceptance tests before entering scope.
