# ADR-0013: Two regions active-active

- **Status:** Accepted · **Date:** 2026-12-05
- **Amended by:** [ADR-0016](0016-local-only-deployment-target.md) — for the current build this applies to the production target only; the laptop deployment is described in the [local deployment profile](../../11-delivery/local-deployment-profile.md).

## Decision
Two AKS regions behind Azure Front Door with latency-based routing and health probes. Caches regional. PostgreSQL single-writer with promotable replica. Region B goes live in phase 4; phases 1–3 run single-region with DR runbook.

## Revisit when
A low-SLA tenant tier justifies single-region deployment for cost.
