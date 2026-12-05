# Reliability and Disaster Recovery

| Field | Value |
|-------|-------|
| Status | Draft v0.1 |
| Owner | SRE Lead |
| Requirements | NFR-REL-001/002, SLO-2/4/5, ADR-0013 |
| Last updated | 2026-12-06 |
| Current deployment | Local laptop (ADR-0016). Multi-region and managed-service recovery are production-target content. Locally: two-stack failover simulation behind Envoy (TC-DR-001 simulated), `pg_dump`/restore and PITR-style WAL archive drills on the local Postgres (TC-DR-002), and Chaos Mesh in kind for pod-level faults. |

## 1. Failure mode and effects analysis (FMEA)

Risk Priority Number (RPN) = Severity × Occurrence × Detection (each 1–10; higher detection score = harder to detect).

| # | Component | Failure mode | Effect | S | O | D | RPN | Mitigation / detection |
|---|-----------|--------------|--------|---|---|---|-----|------------------------|
| F1 | vLLM replica | OOM / crash | In-flight streams fail | 6 | 4 | 2 | 48 | Admission control, KV headroom, PDB, retries on next arm; ALR-SRV-04 |
| F2 | GPU node | Hardware fault (XID) | Replicas lost | 6 | 3 | 2 | 36 | Warm spare, anti-affinity, RB-07 |
| F3 | GPU pool | Regional capacity shortage | Cannot scale | 7 | 4 | 3 | 84 | Frontier burst, second region, reserved base |
| F4 | Frontier API | Outage / throttling | Hard tasks fail; cost spikes on alternatives | 7 | 4 | 2 | 56 | Multiple providers/deployments, breakers, mid arm |
| F5 | Redis | Unavailable | No cache/limits | 5 | 3 | 2 | 30 | Fail-open/closed policy, Enterprise HA |
| F6 | PostgreSQL | Primary failure | Admin blocked | 4 | 2 | 2 | 16 | Zone-redundant HA, config snapshot |
| F7 | Event Hubs | Throttling | Event loss → billing/training gaps | 6 | 3 | 3 | 54 | Buffering, TU auto-inflate, drop alerts |
| F8 | Router policy | Bad policy shipped | Quality/cost regression | 8 | 3 | 4 | 96 | OPE gate, canary, drift auto-pin, kill switch |
| F9 | Adapter | Regression | Quality drop for family | 7 | 4 | 3 | 84 | Eval gates, canary ≤ 5%, auto-rollback |
| F10 | Semantic cache | False hits | Wrong answers | 7 | 3 | 5 | 105 | Thresholds, verifier, sampled re-answer, auto-threshold |
| F11 | PII detector | Miss | PII persisted | 9 | 3 | 5 | 135 | Defence in depth: DQ PII scans, snapshot scans, restricted raw store, RB-11 |
| F12 | Judge | Drift / bias | Wrong gates, reward hacking | 7 | 4 | 5 | 140 | Monthly calibration, bias monitors, verifiable rewards, human sample |
| F13 | Region | Full outage | Half capacity lost | 8 | 2 | 1 | 16 | Active-active, Front Door failover |
| F14 | Gateway | Memory leak / event-loop stall | Latency spikes | 6 | 3 | 3 | 54 | Soak tests, liveness on loop lag, HPA |
| F15 | Spot pool | Mass eviction | Batch delays | 4 | 6 | 2 | 48 | Checkpoints, urgent queue, SLO-5 slack |

Top RPN items (F12, F11, F10, F8) have dedicated tests and alerts; FMEA reviewed quarterly.

## 2. Resilience patterns

| Pattern | Where | Parameters |
|---------|-------|------------|
| Timeouts | Every outbound call | Connect 2 s; TTFT per tier; overall per arm |
| Retries with budget | Gateway → arms | ≤ 1 retry per arm, ≤ 3 attempts, ≤ 10% retry ratio |
| Circuit breaker | Per (arm, region) | Gateway spec §4.7 |
| Bulkheads | Separate connection pools and concurrency limits per tier and per arm; separate node pools per tier | |
| Load shedding | Admission control 503 + Retry-After; batch preemption | |
| Graceful degradation | Embedder down → no semantic cache; Content Safety down → local classifier | |
| Idempotency | Admin, batch, feedback | `Idempotency-Key` |

## 3. Multi-region

- Active-active (phase 4): Front Door latency routing with health probes on `/healthz/deep` (checks Redis, at least one arm per tier).
- Tenant data residency: tenants with `data_region` pinned are routed only to compliant regions (Front Door rules by tenant host or header; gateway rejects mismatches).
- State: Redis/Event Hubs regional; PostgreSQL single writer (region A) with promotable replica (region B); Blob GZRS; lakehouse writes from both regions to region-local storage, consolidated by the pipeline.

## 4. Backup and recovery targets

| Asset | Backup | RPO | RTO | Test |
|-------|--------|-----|-----|------|
| PostgreSQL | PITR (35 d), geo-backup, replica | 5 min | 15 min | TC-DR-002/003 quarterly |
| Blob (models, golden sets, reports) | GZRS + soft delete + WORM | ~15 min (geo) | 1 h | Restore drill quarterly |
| Lakehouse | GZRS + Delta time travel | 1 h | 4 h | Semi-annual |
| Redis | None (derived) | n/a | Warm-up | – |
| MLflow registry | Platform backup + artefacts in Blob | 1 h | 4 h | Semi-annual |
| IaC + config | Git | 0 | Re-apply | Every deploy |
| Key Vault | Soft delete + purge protection; backup of keys | 0 | 1 h | Annual |

## 5. Chaos and game days

Bi-weekly automated chaos in staging (Chaos Mesh): kill gateway pods, kill vLLM pods mid-stream, add 200 ms latency to Redis, drop 5% packets to frontier, evict spot nodes. Quarterly game day in staging (and annually in prod with a change window): region evacuation, PG failover, frontier outage, PII incident tabletop.
