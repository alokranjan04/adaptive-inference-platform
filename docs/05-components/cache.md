# Component Spec: Caching and Endpoint Picking

**Status:** Draft v0.1 · **Phase:** 1 (exact, semantic), 3 (prefix-aware picking, verifier) · **Requirements:** FR-CCH-001..008, FR-GW-018 · **ADR:** 0007

## 1. Four tiers, cheapest first

| Tier | Stores | Where | Saves | Main risk | Control |
|------|--------|-------|-------|-----------|---------|
| Exact | Normalised request hash → response | Redis `xc:*` | Whole call | Stale answer | Per-task TTL, invalidation API |
| Semantic | Prompt embedding → response | Redis vector index `idx:sc` | Whole call | Wrong answer on near-miss | Per-task threshold, verifier, off for creative |
| Prefix (KV) | KV blocks for shared prefixes | vLLM GPU memory (+ optional LMCache CPU tier) | Prefill compute, TTFT | Eviction under load | Prefix caching flag, cache-aware routing |
| Cache-aware routing | Which replica holds which prefix | Endpoint picker | Turns prefix hits into policy | Hot-spotting | Balance against queue + KV |

## 2. Eligibility

A request is cache-eligible (exact and semantic) only if all hold:

- task `cache_mode ≠ off` and `metadata.cache ≠ bypass`;
- `n = 1`; no `tools` with side effects declared (`tool_choice ≠ none` → ineligible by default);
- not `workload ∈ {creative}` and task not `personalised` (semantic) unless task overrides;
- `temperature ≤ 0.3` for semantic (exact allows any temperature only if `seed` is set);
- inbound guard did not flag the prompt.

Responses are written only if: `finish_reason = stop`, outbound guard `allow`, schema valid (when requested), arm quality for the family ≥ floor.

## 3. Exact cache

- Key: `xc:{t:<tenant>}:<task>:<sha256(normalised request)>` (gateway §4.1).
- Value: response body (redacted per tenant PII mode — if `pii_mode` would mask external, the cached value is the response as returned to this tenant), arm, model version, usage, created_at.
- TTL: task `cache_ttl_seconds` (default 24 h, max 30 days).
- Model change invalidation: entries record `model_version`; on promotion of a new production version for the task family, entries older than the promotion are treated as stale if the task sets `invalidate_on_promotion` (default true).

## 4. Semantic cache

- Embedder: small sentence encoder (e.g. bge-small-en class, 384-d; multilingual variant if tenant flags non-English), version-pinned; index tag `embedder_ver` so a new embedder starts a fresh namespace. **Local build:** `nomic-embed-text` (768-d) via Ollama, so the index dimension is a per-embedder-version setting, not a constant.
- Text embedded: the **last user message plus the system prompt hash** (system prompt is matched exactly by hash tag, not embedded) — prevents hits across different instructions.
- Query: KNN k=3 filtered by `@tenant:{id} @task:{name} @sys:{hash} @embedder_ver:{v}`; accept best if cosine ≥ task `semantic_threshold`.
- Default thresholds (to be tuned by BM-4): classification 0.95, extraction 0.97, FAQ/chat 0.93; never below 0.90 without an ADR.
- Verifier (FR-CCH-006): for tasks with `verify_semantic_hits`, a small model (SLM base, no adapter) answers "Does the cached answer correctly answer the new question? yes/no" with a 150 ms budget; `no` or timeout → treat as miss.
- False-hit monitoring: 1% of semantic hits are re-answered by the routed arm in the background and judged for equivalence; false-hit rate per task is a metric (`sopi_semcache_false_hit_ratio`) with an alert at > 2% (ALR-CCH-01), which auto-raises the threshold by 0.01 (max 0.99) and records an audit event.

## 5. Invalidation

`POST /admin/v1/cache:invalidate` with `{tenant_id, task?, entry_id?}` deletes matching keys (SCAN with tenant hash tag; bounded, async job for large sets). Tenant deletion and `training_opt_in` changes do not require cache invalidation, but DSAR deletions do (entries tagged with `subject_key_hash`).

## 6. Prefix caching and endpoint picker

- vLLM `--enable-prefix-caching` on all online pools; prompt templates put stable content first (system prompt, tool schemas, RAG context ordered by doc ID) to maximise shared prefixes. The gateway's prompt-template service enforces this ordering for platform-managed templates.
- Endpoint picker: Kubernetes Gateway API Inference Extension (InferencePool + EPP). Scorers (weights configurable): `prefix_affinity` (approximate prefix hash of first 2k tokens → replicas that served it recently), `queue_depth` (`vllm:num_requests_waiting`), `kv_utilisation` (`vllm:kv_cache_usage_perc`), `lora_affinity` (replica already has the adapter loaded). Filters: drop replicas with KV > 95% or not ready.
- Session affinity (FR-GW-018): `aff:{t}:<session>` → replica; honoured unless that replica's queue score is in the worst 20% of the pool.
- Hot-spot guard: no replica receives > 2× the pool's mean request share over 1 min.

## 7. Telemetry

`sopi_cache_lookups_total{tier,result,task}`, `sopi_cache_hit_ratio` (recording rule), `sopi_semcache_similarity` (histogram), `sopi_semcache_false_hit_ratio{task}`, `sopi_cache_bytes`, `vllm:prefix_cache_hits/queries` (or version equivalent) per pool, `sopi_epp_pick_seconds`, `sopi_epp_prefix_affinity_hits_total`.
