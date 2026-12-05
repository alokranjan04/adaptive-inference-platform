# Governance Framework

| Field | Value |
|-------|-------|
| Status | Draft v0.1 |
| Owner | Product Owner (Alok Ranjan) |
| Frameworks mapped | NIST AI RMF 1.0, ISO/IEC 42001 (AI management system), ISO/IEC 27001, SOC 2 Trust Services Criteria, ITIL 4 change enablement |
| Last updated | 2026-12-05 |

## 1. Purpose

Define who decides what, how changes reach production, how models are risk-managed through their lifecycle, and what evidence proves it. Designed to scale from a 1–4 person team (one person may hold several roles, with separation of duties preserved where listed) to an enterprise operating model.

## 2. Governance bodies and cadence

| Forum | Members | Cadence | Decides |
|-------|---------|---------|---------|
| Architecture Review | Platform Eng Lead, ML Lead, Security Lead, SRE Lead | Weekly (async ADR review) | ADRs, contract changes, new components |
| Model Risk Committee | ML Lead, Risk.Approver, Security Lead, Product Owner | Monthly + ad hoc for high-risk releases | Base model intake, high-risk releases, judge calibration outcomes, exceptions |
| Change Advisory (lightweight) | SRE Lead, Platform Eng Lead | Weekly | Normal changes calendar, freeze windows |
| FinOps Review | FinOps, Product Owner, SRE Lead | Monthly | Capacity plan, reservations, price book, budget policy |
| Data Governance | Data Steward, Security Lead, Legal/DPO | Quarterly | Retention, opt-in policy, DPIAs, sub-processors |
| Phase Gate Review | All leads | End of each phase | Gate 1–4 go/no-go |

## 3. Roles and RACI

Roles: **PO** Product Owner · **PEL** Platform Eng Lead · **MLL** ML Lead · **SRE** SRE Lead · **SEC** Security Lead · **RA** Risk Approver · **DS** Data Steward · **FIN** FinOps · **TA** Tenant Admin · **ENG** Engineers.

R = Responsible, A = Accountable, C = Consulted, I = Informed.

| Activity | PO | PEL | MLL | SRE | SEC | RA | DS | FIN | TA |
|----------|----|-----|-----|-----|-----|----|----|-----|----|
| PRD and requirement changes | A/R | C | C | C | C | I | I | C | I |
| Architecture decisions (ADRs) | I | A/R | C | C | C | I | I | I | – |
| API/event/schema contract changes | I | A/R | C | C | C | – | C | – | I |
| Base model intake | C | C | A/R | C | C | R (approve) | C | C | – |
| Adapter release (low risk) | I | I | A/R | C | – | I | – | – | I |
| High-risk release | I | C | R | C | C | A | – | – | I |
| Router policy release | I | C | A/R | C | – | C | – | C | I |
| Guardrail detector change | I | C | C | C | A/R | C | – | – | I |
| Golden set creation/change | C | – | A/R | – | – | C | C | – | C |
| Judge calibration | – | – | A/R | – | – | C | – | – | – |
| Production change (normal) | I | R | R | A | C | – | – | – | – |
| Incident response | I | R | R | A | R (security) | I | I | I | I |
| Training data snapshot approval | I | – | R | – | C | C | A | – | – |
| Tenant onboarding (incl. opt-in, DPIA) | A | C | – | – | C | C | R | C | R |
| Price book and budgets | C | – | – | C | – | – | – | A/R | I |
| Access reviews | I | C | C | C | A/R | – | C | – | – |
| Audit evidence collection | I | R | R | R | A | R | R | R | – |

## 4. Decision rights summary

| Decision | Who decides | Record |
|----------|-------------|--------|
| Add/change requirement | PO | PR to PRD + CR if Approved status |
| Architecture choice with reversal cost > 1 week | Architecture Review | ADR |
| Ship model/adapter/policy | Automated gates + approvals per risk tier | Eval run + release record + audit |
| Override a failed eval gate (EG-6 only) | MLL + RA | Exception record (§6.4) |
| Emergency change | On-call IC | Emergency CR within 24 h |
| Retention or opt-in policy | Data Governance | Policy register |

## 5. Documentation control (spec-driven development)

1. Documents in `docs/` are versioned with the code (same repo); status in header.
2. Changes to `Approved` documents require a change request (`CR-nnnn`, [template](templates/change-request.md)) linked in the PR.
3. CODEOWNERS: `docs/01-product/` → PO; `docs/02-architecture/` → PEL; `docs/03-data/`, `docs/04-api/` → PEL + DS; `docs/07-evals/` → MLL; `docs/09-security/` → SEC; `docs/10-governance/` → PO + RA.
4. CI checks on docs: Markdown lint, link check, OpenAPI lint (Spectral), SQL parse, traceability check (every FR/NFR has ≥ 1 TC/EG; every TC references an existing requirement).
5. Requirements are never deleted, only marked `Withdrawn` with reason, to keep traceability.

## 6. Change management

### 6.1 Change types

| Type | Examples | Approval | Lead time |
|------|----------|----------|-----------|
| Standard (pre-approved) | Adapter release passing gates; config changes within bounds (λ, quotas); scaling limits | Automated | None |
| Normal | Code release, infra change, new arm, vLLM upgrade, policy type change | PR review + CAB calendar (SRE) | ≥ 1 business day |
| High-risk normal | New base model, new external provider, guardrail detector change, schema-breaking change | Model Risk Committee / Security | ≥ 5 business days |
| Emergency | Rollback, pin, kill switch, security patch | On-call IC | Immediate; retro CR in 24 h |

### 6.2 Release pipeline controls

- Trunk-based development; PRs require green CI, ≥ 1 review (2 for security-sensitive paths).
- Environments promoted via GitOps PRs (`deploy/envs/staging` → `deploy/envs/prod`), never manual.
- Production deploy windows: Mon–Thu, 10:00–16:00 IST (configurable); outside windows requires emergency type.
- Automatic freezes: error-budget burn (FR-REL-003), judge calibration failure, open SEV-1.

### 6.3 Model release controls

Per [release controller](../05-components/release-controller.md): gates → shadow → canary ≤ 5% → bandit; auto-rollback; approvals by risk tier; all recorded.

### 6.4 Exceptions

Exception record: what rule, why, scope, compensating controls, expiry (≤ 30 days), approvers (MLL + RA; SEC for security rules). Exceptions are listed on the governance dashboard and reviewed monthly.

## 7. Model risk management (MRM) lifecycle

| Stage | Activities | Artefacts | Gate |
|-------|------------|-----------|------|
| 1 Intake | Licence/provenance review, security scan, intended use, risk tiering | Intake checklist, model card draft | MRC approval for base models |
| 2 Development | Data snapshot approval, training with lineage | MLflow run, snapshot manifest | Snapshot checks pass |
| 3 Validation | Eval suites EG-1..EG-10, independent review for high-risk (reviewer ≠ developer) | Eval report | Gates pass |
| 4 Approval | Per risk tier | Release record | Approvals |
| 5 Deployment | Shadow, canary, rollout | Release steps | Auto-checks |
| 6 Monitoring | Online evals, drift, SLOs, incidents | Dashboards, alerts | Ongoing thresholds |
| 7 Periodic review | Quarterly per production artefact: performance vs card, incidents, drift, continued need | Review record | Continue / retrain / retire |
| 8 Retirement | Deprecate → retire; keep artefacts and lineage for audit period | Registry stage change | MLL approval |

**Model inventory:** `artefacts` table + MLflow registry is the inventory; each production artefact has an owner, risk tier, model card, last review date. Dashboard shows overdue reviews.

**Risk tiering:**

| Tier | Criteria | Extra controls |
|------|----------|----------------|
| High | New base model; serves `regulated` tenants; restricted data class; external provider | MRC approval, independent validation, quarterly review |
| Medium | Router policy; new adapter family; quantised variant | MLL approval, semi-annual review |
| Low | New version of existing adapter for non-regulated tenants | Automated gates, annual review |

## 8. Data governance

### 8.1 Ownership

Data Steward owns the data catalogue (table owners, classification, retention). Tenants own their data; the platform processes it under contract.

### 8.2 Classification

Public / Internal / Confidential / Restricted (data model §7). Raw prompts/responses and training snapshots are Restricted.

### 8.3 Lineage

Event → silver → gold → snapshot (manifest hash) → MLflow run → artefact → release. Queryable end to end; required for DSAR impact analysis and incident response.

### 8.4 Opt-in revocation

When a tenant revokes `training_opt_in`: future snapshots exclude its data immediately; existing artefacts trained on its data are flagged; contractual terms define whether retraining without the data is required (default: next scheduled round excludes it; no forced retirement unless contract says so). Decision recorded per tenant.

## 9. Compliance mapping (evidence matrix)

| Control objective | NIST AI RMF | ISO/IEC 42001 | SOC 2 | Evidence in this platform |
|-------------------|-------------|---------------|-------|---------------------------|
| AI governance roles and accountability | GOVERN 2 | Cl. 5.3 | CC1.3 | §3 RACI, CODEOWNERS |
| Risk assessment of AI systems | MAP 1–5 | Cl. 6.1, 8.2 | CC3 | Risk tiering, FMEA, threat model, harms analysis |
| Data quality and provenance | MAP 2.3, MEASURE 2 | Annex A.7 | PI1 | DQ checks, snapshot manifests, lineage |
| Performance and safety measurement | MEASURE 1–4 | Cl. 9.1 | CC7 | Eval runs, gates, online evals |
| Change control | MANAGE 1 | Cl. 8.1 | CC8.1 | CRs, PRs, release records, GitOps |
| Incident management | MANAGE 4 | Cl. 10 | CC7.3–7.5 | Runbooks, postmortems |
| Access control | GOVERN 1 | Annex A (27001 A.5.15) | CC6.1–6.3 | Entra RBAC, PIM, access reviews |
| Logging and audit | MEASURE 3 | Cl. 9 | CC7.2 | Audit log, hash chain, traces |
| Third-party/sub-processor management | GOVERN 6 | Annex A.10 | CC9.2 | Provider intake, DPAs |
| Transparency to users | GOVERN 4, MAP 3 | Annex A.8 | – | Model cards, routing headers |
| Privacy | MAP 4, MANAGE 2 | Annex A.7 | P-series | Redaction, opt-in, DSAR, retention |
| Continuous improvement | MANAGE 4 | Cl. 10.1 | CC4 | Quarterly reviews, postmortem actions |

Evidence is collected automatically where possible (CI artefacts, eval reports, audit exports) into `governance-evidence/<quarter>/` in WORM storage.

## 10. KPIs for governance

| KPI | Target |
|-----|--------|
| Production artefacts with current model card and review | 100% |
| Releases with complete evidence (eval run, approvals, CR) | 100% |
| Mean time to rollback (auto) | ≤ 60 s |
| Exceptions open past expiry | 0 |
| Postmortem action items closed on time | ≥ 90% |
| Access review completion (quarterly) | 100% |
| Requirements with test/eval coverage | 100% |
