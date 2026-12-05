# Component Spec: Batch Tier

**Status:** Draft v0.1 · **Phase:** 3 · **Requirements:** FR-BAT-001..006, NFR-PERF-003

## 1. Purpose

Run non-interactive bulk inference (document processing, evals, embedding backfills, synthetic data) cheaply on spot and idle GPUs within 24 h, never competing with interactive traffic at peak.

> **Current build (ADR-0016):** Kueue in kind with CPU/MockArm or `slm` workers; spot eviction is simulated with pod kills; Service Bus is replaced by a Redpanda topic behind the same interface.

## 2. Flow

1. Client uploads JSONL via `POST /v1/files` (`purpose=batch`) → Blob `batch-files/<tenant>/<file_id>`.
2. `POST /v1/batches` → validation job: line count, JSON parse, per-line schema, model/arm eligibility, guardrail pre-scan (inbound PII and injection on each line, FR-BAT-006), token estimate vs tenant `batch_tokens_per_day`.
3. Valid → status `in_progress`; file split into shards of ≤ 1,000 lines (`batch_shards`); a Service Bus message per shard.
4. Kueue `Workload`s (queue `sopi-batch`, ClusterQueue with spot + borrowable idle interactive quota at night) run batch workers.
5. Worker: acquire shard lease → load vLLM offline `LLM` engine for the arm (SLM default; router runs in "batch mode" with λ×2 and no latency term) → process lines → write outputs to `batch-work/<batch>/shard-<n>/` every 100 lines (checkpoint) → mark shard done.
6. When all shards done → `finalizing` → merge into output and error files → `completed`.

## 3. Preemption and spot

- Spot eviction notice (30 s) → worker flushes checkpoint and exits; shard lease expires; another worker resumes from the checkpoint offset.
- Shard retry max 3; then lines marked failed into the error file.
- Interactive pods preempt batch pods via priority classes (FR-BAT-004).

## 4. State machine

```mermaid
stateDiagram-v2
  [*] --> validating
  validating --> failed: invalid input
  validating --> in_progress
  in_progress --> finalizing: all shards done/failed
  in_progress --> cancelling: cancel
  in_progress --> expired: 24h elapsed
  cancelling --> cancelled
  finalizing --> completed
  expired --> [*]
  completed --> [*]
  cancelled --> [*]
  failed --> [*]
```

`expired`: partial results are still written; unfinished lines go to the error file with code `batch_expired`.

## 5. Scheduling to meet 24 h

The scheduler computes a deadline-aware priority: `slack = expires_at − now − est_remaining_time`. Jobs with slack < 4 h are promoted to the `sopi-batch-urgent` queue that may use on-demand capacity; this is the mechanism behind the 99.5% completion SLO (SLO-5).

## 6. Billing

Usage events with `tier=batch`, priced at the tenant batch rate (`frontier-equivalent × (1 − batch_discount)` or self-hosted allocated cost, whichever the contract says).

## 7. Telemetry

`sopi_batch_jobs{status}`, `sopi_batch_lines_total{result}`, `sopi_batch_job_duration_seconds`, `sopi_batch_shard_retries_total`, `sopi_batch_spot_evictions_total`, `sopi_batch_slack_seconds` (gauge per active job).
