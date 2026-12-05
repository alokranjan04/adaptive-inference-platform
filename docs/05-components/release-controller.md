# Component Spec: Release Controller

**Status:** Draft v0.1 · **Phase:** 2 (freezes, manual promote), 4 (automated shadow/canary) · **Requirements:** FR-REL-001..004, FR-EVL-003, G-4

## 1. Purpose

Own all traffic weights for model versions, adapters and router policies. Move candidates through shadow and canary automatically, and roll back faster than a human can.

## 2. Release plan (default)

| Step | Stage | Weight | Min duration | Min requests | Pass criteria |
|------|-------|--------|--------------|--------------|---------------|
| 0 | Pre-check | 0 | – | – | Passing eval runs for all required suites; no active freeze; approvals per risk tier |
| 1 | Shadow | 0 (mirror) | 24 h | 2,000 | Shadow judge win-rate vs production ≥ production − 0.02; error rate ≤ prod; p95 TTFT ≤ SLO |
| 2 | Canary | 1% | 6 h | 2,000 | Same, on live traffic + feedback rates not worse (two-proportion test, α = 0.05) |
| 3 | Canary | 5% | 12 h | 5,000 | Same |
| 4 | Handover | bandit-managed (router policy may allocate freely within floor) | – | – | – |

Shadow: the gateway mirrors sampled requests (async, after response) to the candidate; responses are judged, never returned; shadow cost is tracked separately.

## 3. Automatic rollback triggers (evaluated every 60 s)

| Signal | Threshold |
|--------|-----------|
| Error rate (5xx + schema failures) for candidate | > 2× production and > 1% absolute over 10 min |
| p95 TTFT | > 1.2 × SLO over 10 min |
| Error-budget burn | Fast-burn alert (14.4× over 1 h) for candidate's SLO |
| Online judge score | Candidate − production < −0.05 with ≥ 200 judged items |
| Negative feedback rate | Significantly higher (α = 0.01) |
| Safety | Any critical safety event attributable to candidate |

Rollback = set candidate weight to 0 in one transaction, restore previous production binding, invalidate config cache, emit `release` event, page owner (ALR-REL-01). Target: weight at 0 within 60 s of trigger (TC-REL-005).

## 4. Freezes (FR-REL-003)

A freeze is created automatically when any production model version burns > 25% of its monthly error budget within 24 h, or the judge calibration fails, or a SEV-1 is open. While frozen, no release can advance past its current step (rollbacks still allowed). Freezes are lifted manually by Platform.Operator with a reason (audited).

## 5. Approvals by risk tier

| Change | Risk tier | Approval |
|--------|-----------|----------|
| New adapter version for existing family | Low | Automated gates only |
| Router policy (same feature set) | Medium | ML Lead |
| New base model / quantised variant | High | ML Lead + Risk.Approver |
| New arm provider (external API) | High | Security Lead + Risk.Approver + Legal (DPA) |
| Guardrail detector change | High | Security Lead |

## 6. Implementation

Python reconciler (leader-elected via Kubernetes Lease), reads `releases`/`release_steps`, Prometheus and quality metrics; writes `adapter_bindings` weights / `routing_policies.stage` / `pol:<workload>:active` pointer, all with audit records. Idempotent: each reconcile computes desired state from DB and applies diffs.
