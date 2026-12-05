# ADR-0007: Semantic cache per task, off by default for creative tasks

- **Status:** Accepted · **Date:** 2026-12-05

## Decision
Semantic cache is enabled per task with its own similarity threshold (tuned in BM-4), scoped per tenant, off by default for `creative`/`personalised` tasks and for `temperature > 0.3`. High-risk tasks verify hits. Storage: Redis vector index (Azure Cache for Redis Enterprise with RediSearch); Azure AI Search is the alternative if index size exceeds Redis memory economics.

## Alternatives
Global semantic cache (unacceptable false-hit and cross-tenant risk).

## Revisit when
The verifier shows near-zero false hits on a task for 30 days → raise threshold leniency or enable for more tasks.
