# Data Model Specification

| Field | Value |
|-------|-------|
| Status | Draft v0.1 |
| Owner | Platform Eng Lead + Data Steward |
| Contracts | [schema.sql](schema.sql) (control plane), [event-schemas.md](event-schemas.md) (events) |
| Last updated | 2026-12-05 |

## 1. Data stores at a glance

| Store | Technology (Azure / local) | Holds | Source of truth? | Criticality | Backup |
|-------|----------------------------|-------|------------------|-------------|--------|
| Control-plane DB | PostgreSQL Flexible Server 16 / Postgres container | Tenants, keys, tasks, arms, artefact index, policies, releases, evals, batches, usage aggregates, audit | **Yes** | Tier 0 | PITR 35 days, geo-redundant backup, cross-region replica |
| Hot cache | Azure Cache for Redis Enterprise (RediSearch) / Redis 8 | Exact cache, semantic vectors, rate-limit buckets, breaker state, session affinity, config cache | No (derived) | Tier 1 (degrades gracefully) | None; rebuilt |
| Event bus | Event Hubs (Kafka) / Redpanda | Request, decision, usage, feedback, guardrail, judge events | Transit | Tier 1 | 7-day retention + Capture |
| Lakehouse | ADLS Gen2 + Delta Lake / SeaweedFS (S3) + delta-rs | All events (bronze/silver/gold), training datasets, OPE datasets | **Yes** for history | Tier 1 | GZRS, Delta time travel 30 days |
| Object store | Blob Storage / SeaweedFS (S3) | Model weights, adapters, batch files, golden sets, eval reports, checkpoints | **Yes** for artefacts | Tier 0 for weights | GZRS, soft delete 14 days, immutability for golden sets |
| Model registry | Azure ML registry (MLflow) / MLflow container | Artefact versions, lineage, metrics, model cards | **Yes** for lineage | Tier 1 | Platform-managed |
| Secrets | Key Vault / `.env` + sops | Pepper for key hashing, provider keys, CMKs | Yes | Tier 0 | Soft delete + purge protection |

## 2. Entity-relationship overview (control plane)

```mermaid
erDiagram
  TENANTS ||--o{ API_KEYS : has
  TENANTS ||--o{ TENANT_QUOTAS : has
  TENANTS ||--o{ TASKS : registers
  TENANTS ||--|| GUARDRAIL_POLICIES : configures
  TENANTS ||--o{ ROUTING_PINS : "may pin"
  TENANTS ||--o{ FILES : uploads
  TENANTS ||--o{ BATCHES : submits
  BATCHES ||--o{ BATCH_SHARDS : "split into"
  FILES ||--o{ BATCHES : "input/output"
  ARMS ||--o{ ARTEFACTS : serves
  ARTEFACTS ||--o{ ARTEFACTS : "parent of"
  ARTEFACTS ||--o{ ADAPTER_BINDINGS : "bound by"
  ARTEFACTS ||--o{ EVAL_RUNS : "evaluated in"
  GOLDEN_SETS ||--o{ EVAL_RUNS : "used by"
  EVAL_RUNS ||--o{ EVAL_GATE_RESULTS : produces
  ARTEFACTS ||--o{ RELEASES : "released via"
  RELEASES ||--o{ RELEASE_STEPS : has
  ROUTING_POLICIES }o--|| ARTEFACTS : "params in"
  ARMS ||--o{ PRICE_BOOK : priced
  TENANTS ||--o{ USAGE_DAILY : accrues
  TENANTS ||--o{ DELETION_REQUESTS : requests
```

## 3. Control-plane entities

The DDL in [schema.sql](schema.sql) is normative. This section explains semantics and invariants that the DDL cannot fully express.

### 3.1 Tenancy

| Entity | Key fields | Invariants |
|--------|------------|------------|
| `tenants` | `slug`, `data_region`, `regulated`, `training_opt_in`, `pii_mode`, `budget_mode`, `monthly_budget_usd`, `lambda_cost`, `mu_latency`, `exploration_cap` | `regulated ⇒ exploration_cap = 0` (DB check). Changing `training_opt_in` from true to false triggers purge of the tenant's rows from future snapshots (not from already-trained artefacts; see governance §8.4). Deleted tenants keep audit rows. |
| `api_keys` | `prefix`, `key_hash`, `scopes`, limits | Secret shown once at creation. Hash = HMAC-SHA256 with a Key Vault pepper. Lookup by `prefix` then constant-time compare. |
| `tenant_quotas` | per tier RPM/TPM/concurrency | Effective limit = min(tenant quota, key override). |
| `tasks` | `name`, `task_family`, `workload`, `tier`, token limits, cache policy, cascade policy, `data_class`, `quality_floor` | `exact_and_semantic ⇒ semantic_threshold not null`. A request's task resolves to `general` if unknown (FR-GW-005). |

### 3.2 Configuration caching contract

The gateway caches `tenants`, `api_keys` (by prefix), `tenant_quotas`, `tasks`, `routing_pins`, `routing_policies` (production), `adapter_bindings`, `guardrail_policies`, `price_book` (active), `feature_flags`:

- Refresh every 30 s (full snapshot by `updated_at > last_seen`).
- Immediate invalidation via Redis pub/sub channel `sopi:config:invalidate` published by the Admin API after commit.
- Revoked keys MUST stop working within 5 s (pub/sub) and at worst 30 s (poll). Test: TC-SEC-006.

### 3.3 Models, arms and pricing

| Entity | Purpose |
|--------|---------|
| `arms` | Logical model endpoints the router chooses between. |
| `artefacts` | Runtime index of every versioned artefact (base model, adapter, quantised variant, router policy, prompt template, judge, embedder). MLflow holds the files and lineage; this table holds what the runtime needs: URI, SHA-256, stage. |
| `adapter_bindings` | Which adapter answers (tenant, task_family) on the SLM, with weights owned by the release controller. Sum of weights for production+canary per (tenant, task_family) MUST equal 1.0 (checked by the release controller in the same transaction). |
| `price_book` | Versioned prices; one version is active at a time per (arm, region). |

Artefact lifecycle: `candidate → evaluating → (rejected | shadow) → canary → production → deprecated → retired`. Only the release controller may move an artefact to `shadow`, `canary` or `production`.

### 3.4 Routing

- `routing_policies`: one `production` policy per workload (partial unique index). Static policies store their table in `static_table`:

```json
{ "rules": [
    {"task_family": "extraction", "arm": "slm", "fallback": ["mid", "frontier"]},
    {"task_family": "*", "workload": "coding_agent", "arm": "frontier"},
    {"task_family": "*", "arm": "mid", "fallback": ["frontier"]}
] }
```

- `routing_pins`: hard rules evaluated by ascending `priority`; expired pins are ignored.

### 3.5 Evaluation and release

`golden_sets` (immutable once `frozen`), `eval_runs`, `eval_gate_results`, `releases`, `release_steps`, `promotion_freezes`. A `releases` row cannot leave `pending` unless the candidate has a `passed` eval run for every required suite (enforced in the release controller; TC-REL-001).

### 3.6 Batch

`files`, `batches`, `batch_shards`. Shard leases (`lease_until`) guarantee at most one active worker per shard; a worker extends its lease every 60 s. Status machine in the [batch spec](../05-components/batch.md#4-state-machine).

### 3.7 Usage and cost

Per-request usage lives in the lakehouse (`silver.usage`). `usage_daily` holds settled daily aggregates for billing and dashboards, including `frontier_equiv_usd` (cost of the same tokens on the frontier arm) so savings are computable per tenant.

### 3.8 Audit

`audit_log` is append-only (trigger blocks UPDATE/DELETE) and hash-chained: `row_hash = sha256(prev_hash || canonical_json(row without hashes))`. A daily job verifies the chain and anchors the latest hash to an immutable Blob container (WORM, 7-year retention). Writers use a single-row advisory lock to serialise chain appends.

## 4. Redis keyspace

All keys are prefixed `sopi:{region}:`. Hash tags `{t:<tenant_id>}` keep a tenant's keys on one shard where atomic multi-key operations are needed.

| Key pattern | Type | TTL | Purpose | Written by |
|-------------|------|-----|---------|------------|
| `rl:{t:<tenant>}:<key_id>:<tier>:rpm` | string (counter) | 60 s | Sliding-window request counter (Lua) | Gateway |
| `rl:{t:<tenant>}:<key_id>:<tier>:tpm` | string | 60 s | Token counter (reserve on admit, reconcile on finish) | Gateway |
| `cc:{t:<tenant>}:inflight:<tier>` | string | 300 s safety | Concurrent request count | Gateway |
| `budget:{t:<tenant>}:<YYYY-MM>` | string (float, micro-USD int) | 40 days | Month-to-date spend | Gateway (INCRBY) |
| `xc:{t:<tenant>}:<task>:<sha256>` | hash {body, arm, model_version, created_at, usage} | task TTL | Exact cache | Gateway |
| `sc:{t:<tenant>}:<task>:<entry_id>` | hash {vector, response, …} | task TTL | Semantic cache entry, indexed by `idx:sc` (HNSW, cosine, dim per embedder) with TAG fields `tenant`, `task`, `embedder_ver` | Gateway |
| `cb:<arm>:<region>` | hash {state, opened_at, failures, successes} | none | Circuit breaker state | Gateway |
| `aff:{t:<tenant>}:<session_id>` | string (replica id) | 30 min | Session affinity | Gateway |
| `cfg:snapshot:<version>` | string (compressed JSON) | 10 min | Config snapshot fan-out | Admin API |
| `sopi:config:invalidate` | pub/sub channel | – | Config invalidation | Admin API |
| `pol:<workload>:active` | string (policy_id) | none | Active router policy pointer | Release controller |

Rules: no raw PII in any value (redacted text only); no key without a TTL except breaker/policy pointers; eviction policy `volatile-lru`; memory alert at 80%.

## 5. Lakehouse (Delta Lake on ADLS Gen2)

Medallion layout: `abfss://lake@<acct>/sopi/{bronze|silver|gold}/<table>/`. Partitioned by `event_date` and `tenant_id` hash bucket (64). Schemas in [event-schemas.md](event-schemas.md).

| Layer | Table | Grain | Key | Contents | Retention |
|-------|-------|-------|-----|----------|-----------|
| bronze | `request_events` | request | `event_id` | As emitted (already redacted) | 13 months |
| bronze | `routing_decisions` | request | `event_id` | Context features, propensities | 13 months |
| bronze | `usage_events` | request | `event_id` | Tokens, cost | 13 months |
| bronze | `feedback_events` | feedback | `event_id` | Signals | 13 months |
| bronze | `guardrail_events` | check | `event_id` | Detector outputs (no raw text) | 13 months |
| restricted | `raw_payloads` | request | `request_id` | Encrypted raw prompt/response for opted-in tenants (needed for training & debugging) | `tenants.raw_retention_days` (≤ 30) |
| silver | `requests` | request | `request_id` | Deduped join of request + decision + usage + latest feedback | 13 months |
| silver | `judge_labels` | (request, judge) | `label_id` | Judge scores, rationale hash, judge version | 13 months |
| silver | `human_labels` | (request, rater) | `label_id` | Human review labels | 3 years |
| gold | `sft_examples` | example | `example_id` | Prompt + target (teacher answer), task family, provenance | Per snapshot |
| gold | `preference_pairs` | pair | `pair_id` | Prompt, chosen, rejected, margin, source | Per snapshot |
| gold | `router_ope_dataset` | decision | `request_id` | Context, action, propensity, reward components | 13 months |
| gold | `cost_daily` | day × tenant × task × arm | composite | Settled cost | 3 years |
| gold | `quality_daily` | day × tenant × task × arm | composite | Judge win-rate, feedback rates, schema violation rate | 3 years |

### 5.1 Training snapshots

A snapshot is an immutable Delta version export (Parquet) of a gold table filtered by: `training_opt_in = true` at snapshot time, not in `deletion_requests`, PII scan clean (FR-LRN-007), dedup (MinHash, Jaccard ≥ 0.9), and golden-set decontamination (n-gram overlap with any golden item → excluded). Snapshot manifest records row count, filters, source Delta versions and `sha256` of the manifest = `data_snapshot_hash`.

### 5.2 Data quality checks (run on every silver/gold write)

| Check | Rule | Action on fail |
|-------|------|----------------|
| Schema | Matches registered schema version | Quarantine batch |
| Uniqueness | `event_id` unique per table | Dedupe, alert if > 0.1% |
| Completeness | Every `request_events` row has a `usage_events` row within 1 h | Alert |
| Validity | tokens ≥ 0; cost ≥ 0; propensity in (0,1] | Quarantine row |
| PII | Presidio scan on 1% sample of text fields | Page Security on any hit |
| Freshness | Bronze lag p95 ≤ 15 min (FR-LRN-001) | Alert ALR-DAT-01 |

## 6. Blob layout

| Container | Path pattern | Immutability | Notes |
|-----------|--------------|--------------|-------|
| `models` | `<model_name>/<version>/` (safetensors, config, tokenizer, `SHA256SUMS`) | Version-level WORM after registration | Only `safetensors` (C-3) |
| `adapters` | `<family>/<tenant or shared>/<version>/` | WORM after registration | |
| `batch-files` | `<tenant_id>/<file_id>` | No | Lifecycle delete at `expires_at` |
| `batch-work` | `<batch_id>/shard-<n>/checkpoint.jsonl` | No | Deleted 7 days after completion |
| `golden-sets` | `<family>/<version>/items.jsonl` | WORM (legal hold) | |
| `eval-reports` | `<eval_run_id>/report.{json,html}` | WORM 3 years | |
| `training-snapshots` | `<snapshot_hash>/` | WORM until artefacts retired | |
| `audit-anchors` | `<date>.json` | WORM 7 years | |

## 7. Data classification and retention

| Data | Class | Retention | Deletion method |
|------|-------|-----------|-----------------|
| Raw prompts/responses | Restricted | ≤ 30 days (per tenant, 0 allowed) | Partition drop + VACUUM |
| Redacted events | Confidential | 13 months | Partition drop |
| Aggregates (`usage_daily`, `cost_daily`) | Internal | 3 years | Scheduled delete |
| Audit log | Confidential | 7 years | Not deletable (legal basis) |
| Caches | Confidential | Task TTL (default 24 h) | TTL / invalidation API |
| Golden sets | Confidential | Life of task family + 3 years | Manual with approval |
| Training snapshots | Restricted | Until all derived artefacts retired + 1 year | Governance-approved delete |

Deletion requests (FR-ADM-003) resolve a subject key to request IDs through the `subject_key_hash` column carried in events when tenants supply `metadata.subject_id`; matching rows are removed from Redis, raw payloads, silver/gold (Delta DELETE + VACUUM) and excluded from future snapshots.

## 8. Migrations and evolution

- Alembic per service that owns tables (Admin API owns tenancy/config; batch owns files/batches; release controller owns releases/evals). One migration repo, one owner per table (see CODEOWNERS).
- Expand → migrate → contract pattern; no destructive change in the same release as the code that stops using a column.
- Event schemas: additive changes bump minor (`1.1`); breaking changes create a new topic suffix `.v2` and run both for one release.
