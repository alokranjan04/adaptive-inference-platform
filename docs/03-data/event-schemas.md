# Event Schemas

| Field | Value |
|-------|-------|
| Status | Draft v0.1 |
| Owner | Platform Eng Lead + Data Steward |
| Encoding | JSON (UTF-8) on the wire; Delta/Parquet at rest. JSON Schemas live in `schemas/events/*.json` in the code repo and are generated from Pydantic models; this document is normative for field meaning. |
| Last updated | 2026-12-05 |

## 1. Envelope (all events)

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `event_id` | string (UUIDv7) | Y | Idempotency/dedup key |
| `event_type` | string | Y | `request`, `routing_decision`, `usage`, `feedback`, `guardrail`, `judge_label`, `release` |
| `schema_version` | string | Y | `MAJOR.MINOR` |
| `occurred_at` | RFC 3339 UTC, ms | Y | |
| `region` | string | Y | |
| `tenant_id` | UUID | Y | |
| `request_id` | string | Y (except `release`) | `req_<ulid>` |
| `trace_id` | 32 hex | Y | W3C trace id |
| `producer` | string | Y | `gateway@<version>` |

Topics (Kafka): `sopi.requests.v1`, `sopi.decisions.v1`, `sopi.usage.v1`, `sopi.feedback.v1`, `sopi.guardrails.v1`, `sopi.labels.v1`, `sopi.releases.v1`. Partition key: `tenant_id`. Delivery: at-least-once; producers use idempotent mode; consumers dedupe on `event_id`.

## 2. `request` (v1.0)

| Field | Type | Notes |
|-------|------|-------|
| `api` | enum `chat.completions`, `embeddings`, `batch.line` | |
| `task_name`, `task_family`, `workload`, `tier` | string | Resolved values |
| `requested_model` | string | e.g. `auto` |
| `key_id` | UUID | Never the key itself |
| `session_id_hash` | string? | HMAC of `metadata.session_id` |
| `subject_key_hash` | string? | HMAC of `metadata.subject_id` (for DSAR) |
| `prompt_redacted` | string? | Redacted messages serialised (omitted when tenant `raw_retention_days = 0` and no training opt-in) |
| `prompt_sha256` | string | Of normalised redacted prompt |
| `prompt_tokens_est` | int | Pre-call estimate |
| `params` | object | `temperature`, `top_p`, `max_tokens`, `response_format.type`, `tools_count`, `stream` |
| `cache_result` | enum `hit-exact`, `hit-semantic`, `miss`, `bypass`, `ineligible` | |
| `semantic_similarity` | float? | On semantic hit or nearest miss |
| `final_arm` | string | After cascade |
| `model_version` | string | `artefact name@version` |
| `adapter_version` | string? | |
| `cascade_path` | string[] | e.g. `["slm","mid"]` |
| `status` | enum `ok`, `client_error`, `upstream_error`, `guardrail_blocked`, `cancelled`, `timeout`, `rate_limited`, `budget_exceeded` | |
| `http_status` | int | |
| `error_code` | string? | From error catalog |
| `ttft_ms`, `e2e_ms`, `queue_ms`, `gateway_overhead_ms` | int | |
| `itl_ms_p50`, `itl_ms_p95` | float? | Streaming only |
| `response_redacted` | string? | As for prompt |
| `response_sha256` | string? | |
| `finish_reason` | string? | |
| `schema_valid` | bool? | When `json_schema` requested |
| `confidence` | float? | Mean token log-prob (self-hosted arms) |
| `training_eligible` | bool | `tenant.training_opt_in` at request time |

## 3. `routing_decision` (v1.0)

| Field | Type | Notes |
|-------|------|-------|
| `policy_id`, `policy_version`, `policy_type` | string | |
| `feature_set_version` | string | |
| `features` | object | Named numeric features (see router spec §4); embedding stored as `embedding_ref` (vector id), not inline |
| `eligible_arms` | string[] | After hard rules |
| `rules_applied` | string[] | e.g. `pin:<pin_id>`, `breaker_open:mid` |
| `arm_scores` | object {arm: float} | Policy scores (UCB or sampled values) |
| `arm_probabilities` | object {arm: float} | Full action distribution; sums to 1 |
| `chosen_arm` | string | First arm tried |
| `propensity` | float (0,1] | `arm_probabilities[chosen_arm]` |
| `explored` | bool | Exploration action |
| `decision_ms` | float | |

## 4. `usage` (v1.0)

| Field | Type | Notes |
|-------|------|-------|
| `arm`, `model_version`, `tier` | string | One event per arm attempt (cascade produces several) |
| `attempt` | int | 1-based |
| `input_tokens`, `output_tokens`, `cached_input_tokens` | int | From upstream usage |
| `cost_usd` | decimal string | |
| `cost_basis` | enum `direct`, `allocated_estimate` | |
| `frontier_equiv_usd` | decimal string | |
| `price_book_version` | int | |
| `gpu_pool` | string? | Self-hosted only |

## 5. `feedback` (v1.0)

| Field | Type | Notes |
|-------|------|-------|
| `signal` | enum `thumbs`, `task_success`, `edit`, `retry`, `escalation`, `rating` | |
| `value` | number | thumbs: −1/+1; task_success: 0/1; rating: 1..5; edit: normalised edit distance 0..1 |
| `source` | enum `user`, `app`, `implicit` | `implicit` = derived by platform (e.g. retry within 60 s with similar prompt) |
| `comment_redacted` | string? | |

## 6. `guardrail` (v1.0)

| Field | Type | Notes |
|-------|------|-------|
| `stage` | enum `inbound`, `outbound` | |
| `detector` | enum `pii`, `prompt_injection`, `jailbreak`, `content_safety`, `schema`, `groundedness`, `blocklist` | |
| `detector_version` | string | |
| `result` | object | Entity types + counts for PII (never values); categories + severities for safety; scores |
| `action` | enum `allow`, `flag`, `mask`, `block` | |
| `latency_ms` | float | |

## 7. `judge_label` (v1.0)

| Field | Type | Notes |
|-------|------|-------|
| `label_id` | UUID | |
| `judge_artefact` | string | name@version |
| `rubric_version` | string | |
| `mode` | enum `pairwise`, `pointwise` | |
| `compared_with` | string? | Reference arm/version for pairwise |
| `score` | float | Pointwise 1..10 normalised to 0..1; pairwise win=1, tie=0.5, loss=0 |
| `position_swapped` | bool | Pairwise runs both orders; label stored per order |
| `criteria` | object | Per-criterion scores (helpfulness, correctness, groundedness, format) |
| `rationale_sha256` | string | Rationale text stored in restricted table only |

## 8. `release` (v1.0)

`release_id`, `artefact_id`, `action` (`start`, `step`, `promote`, `rollback`, `abort`, `freeze`, `unfreeze`), `weight_before`, `weight_after`, `reason`, `evidence` (object), `actor`.

## 9. Reward derivation (gold.router_ope_dataset)

Computed nightly per request and joined to the decision:

```
quality = w_j · judge_score            (if judged)
        + w_f · feedback_score         (thumbs/task_success mapped to 0..1)
        + w_s · schema_valid           (extraction/structured tasks)
        − w_r · retried_within_60s
        (weights per workload; renormalised over the signals present; null if none)
cost_norm       = total_cost_all_attempts / frontier_equiv_usd   (clip [0, 2])
latency_penalty = max(0, ttft_ms / ttft_slo_ms − 1)              (clip [0, 3])
reward = quality − λ_tenant · cost_norm − μ_tenant · latency_penalty
```

Requests with no quality signal are excluded from reward-model training but kept for cost/latency analysis. See [router spec §5](../05-components/router.md#5-reward).
