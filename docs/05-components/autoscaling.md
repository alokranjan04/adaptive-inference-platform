# Component Spec: Autoscaling and Capacity

**Status:** Draft v0.1 · **Phase:** 2 · **Requirements:** FR-SCL-001..004, FR-GW-010 · **ADR:** 0012

> **Current build (ADR-0016):** KEDA and Kueue run in kind and scale MockArm deployments that export vLLM-compatible metrics. Node autoscaling, warm-spare nodes and GPU cold start are production-target behaviour, verified by config validation only.

## 1. Principles

GPU capacity is slow to add (new node + model load = minutes). Scale on **leading** signals (queue, KV), keep warm capacity, shed or divert load (frontier burst) rather than letting latency collapse. GPU utilisation is observed, never a trigger.

## 2. Pod scaling (KEDA `ScaledObject` per vLLM deployment)

| Trigger | Query (Prometheus) | Threshold | Window |
|---------|--------------------|-----------|--------|
| Queue time | `histogram_quantile(0.95, sum by (le) (rate(vllm:request_queue_time_seconds_bucket{pool="$P"}[1m])))` | > 0.5 s | 30 s |
| Waiting requests per replica | `avg(vllm:num_requests_waiting{pool="$P"})` | > 4 | 30 s |
| KV-cache use | `avg(vllm:kv_cache_usage_perc{pool="$P"})` | > 0.85 | 60 s |
| Tokens/s per replica | `sum(rate(vllm:generation_tokens_total{pool="$P"}[1m])) / count(up{pool="$P"})` | > target from BM-1 | 60 s |

Scale-in: all triggers below 50% of threshold for 10 min; at most 1 replica per 5 min; never below `minReplicas` (interactive ≥ 2 per region).

## 3. Node scaling

AKS cluster autoscaler (or Node Auto-Provisioning) per GPU pool. `scale-down-unneeded-time` 15 min for GPU pools. **Warm spare:** a low-priority placeholder pod (`sopi-warm-spare`, priority −10, requests one full GPU node) keeps one extra node running per interactive pool; real pods preempt it instantly and the autoscaler then provisions a new spare.

## 4. Cold start budget (SLM, target ≤ 3 min)

| Step | Target | Technique |
|------|--------|-----------|
| Node provision (if needed) | covered by warm spare | |
| Image pull | ≤ 30 s | Image pre-pulled via DaemonSet; artifact streaming |
| Weights to GPU | ≤ 60 s | Pre-staged on NVMe; safetensors; BlobFuse2 with local cache as fallback |
| Engine init + CUDA graphs | ≤ 60 s | Pinned versions; cache compiled artefacts on node |
| Readiness probe | ≤ 10 s | |

## 5. Scale to zero and adapters

- Adapters unused for 30 min are evicted from GPU (vLLM LRU by `--max-loras`); from node cache after 24 h.
- A base-model deployment with < 1 request/min for 2 h MAY scale to zero (flag per arm; never for interactive SLM). While it warms, the router excludes it (breaker-like `warming` state) so requests go to the next arm.

## 6. Admission control (FR-GW-010)

Per pool, the endpoint picker exports `free_kv_tokens` (sum over ready replicas of KV capacity × (1 − usage)). The gateway admits a request if `est_tokens ≤ free_kv_tokens × 0.8 − reserved_inflight`; otherwise: interactive → try next arm (cascade) or 503 `capacity_exceeded` with `Retry-After: 2`; standard → queue up to 2 s; batch never uses online pools.

## 7. Capacity planning

Monthly: from BM-1 goodput per replica at SLO, the 95th-percentile hourly demand per pool, peak-to-average ratio and region count, compute required replicas; reserve nodes for the base (≥ 70% expected utilisation); burst to frontier. Output a capacity report (template in governance) reviewed by FinOps + SRE.
