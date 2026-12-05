# ADR-0012: Reserved base + spot for batch + frontier burst

- **Status:** Accepted · **Date:** 2026-12-05
- **Amended by:** [ADR-0016](0016-local-only-deployment-target.md) — for the current build this applies to the production target only; the laptop deployment is described in the [local deployment profile](../../11-delivery/local-deployment-profile.md).

## Decision
Reserve (1-year) GPU nodes for base interactive load sized from BM-1 goodput; use spot for batch and training; burst to frontier APIs (not on-demand GPUs) during peaks or capacity shortages.

## Revisit when
Reserved-node utilisation < 40% for a month (downsize) or frontier burst > 20% of traffic for a month (add reserved capacity).
