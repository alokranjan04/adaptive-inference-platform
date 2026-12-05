# Component Spec: Serving (vLLM on AKS)

**Status:** Draft v0.1 · **Phase:** 2 · **Requirements:** FR-SRV-001..007, FR-SCL-004 · **ADRs:** 0001, 0003, 0006, 0014

> **Current build (ADR-0016):** the laptop runs `slm` = Qwen2.5-1.5B-Instruct + LoRA on vLLM (RTX 4060), `mid` = Qwen2.5-7B Q4 on Ollama (CPU), `frontier` = MockArm. The table below is the production target; its Helm values are validated, not deployed. See the [local deployment profile](../11-delivery/local-deployment-profile.md#2-arm-mapping-laptop--production).

## 1. Model fleet

| Arm | Base | Hardware | Parallelism | Precision | Key flags |
|-----|------|----------|-------------|-----------|-----------|
| `slm` | ~8B, GQA, permissive licence (OQ-1) | A100 80GB or L40S 48GB, 1 GPU/replica | Data parallel replicas | AWQ INT4 (A100/L40S) or FP8 (H100) | `--enable-lora --max-loras 16 --max-lora-rank 64 --max-cpu-loras 64 --enable-prefix-caching --enable-chunked-prefill` |
| `mid` | ~70B same family | 1× ND H100 v5 node (8 GPUs) | TP=4 (two replicas per node) or TP=8 | FP8 weights + FP8 KV | `--tensor-parallel-size 4 --kv-cache-dtype fp8 --enable-prefix-caching --enable-chunked-prefill` |
| `embed` | Small embedding model | CPU or shared L4/L40S | Replicas | FP16 | vLLM embedding/pooling mode or ONNX server |
| `frontier-*` | External | – | – | – | – |

Values for `--max-num-seqs`, `--max-num-batched-tokens`, `--gpu-memory-utilization` (start 0.90) are set per model from BM-1 load tests and recorded in the Helm values with the BM run ID.

## 2. KV-cache sizing (worked examples; verify with each model's config)

`KV bytes/token = 2 × n_layers × n_kv_heads × d_head × bytes_per_element`

| Model class | Layers | KV heads | d_head | FP16 per token | 8k-token sequence | FP8 KV per token |
|-------------|--------|----------|--------|----------------|-------------------|------------------|
| 70B (GQA-8) | 80 | 8 | 128 | 320 KiB | 2.5 GiB | 160 KiB |
| 8B (GQA-8) | 32 | 8 | 128 | 128 KiB | 1.0 GiB | 64 KiB |

Admission control (gateway stage `Admit`) uses these per-model constants (`kv_bytes_per_token` in the arm config) to estimate a request's footprint = (prompt + max_tokens) × bytes/token, and compares it to the pool's free KV capacity reported by the endpoint picker.

## 3. Deployment

- One Kubernetes `Deployment` per (arm, pool, region), exposed through an `InferencePool`.
- Container: pinned vLLM image (digest, not tag), plus an init container that pulls weights from Blob to local NVMe (`/mnt/models`) and verifies SHA-256 against the registry (FR-SRV-006). Weights already present on the node (DaemonSet pre-stage) are verified, not re-downloaded.
- Adapters: loaded on demand via vLLM's runtime LoRA loading from a node-local cache populated from Blob (`adapters` container); adapter names = `<family>/<tenant|shared>/<version>`.
- Readiness: `/health` plus a synthetic 1-token generation must succeed; startup probe allows 15 min for the 70B model.
- Graceful shutdown: `preStop` stops accepting new requests (readiness false), drains in-flight up to 120 s.
- Pod anti-affinity across nodes/zones; PodDisruptionBudget `maxUnavailable: 1`.
- Priority classes: `sopi-interactive` (1000), `sopi-standard` (900), `sopi-batch` (100, preemptible).

## 4. Speculative decoding

Only on interactive pools and only if BM-1 shows ≥ 15% ITL improvement at p95 with no goodput loss at target load. Candidates: n-gram (prompt lookup) for extraction/RAG; draft/EAGLE head for chat.

## 5. Engine upgrade procedure

See RB-12. Summary: bump digest in `staging`, run BM-1 regression (goodput ±5%), metric-name contract test (TC-OBS-004), eval gates on all quantised variants, then canary one replica in prod for 24 h.

## 6. Telemetry (from vLLM; names verified per pinned version by TC-OBS-004)

`vllm:num_requests_running`, `vllm:num_requests_waiting`, `vllm:kv_cache_usage_perc` (V1; older `vllm:gpu_cache_usage_perc`), `vllm:time_to_first_token_seconds`, `vllm:inter_token_latency_seconds` / `time_per_output_token`, `vllm:e2e_request_latency_seconds`, `vllm:prompt_tokens_total`, `vllm:generation_tokens_total`, `vllm:num_preemptions_total`, prefix-cache hit counters. GPU: DCGM exporter (`DCGM_FI_DEV_GPU_UTIL`, `DCGM_FI_DEV_FB_USED`, `DCGM_FI_PROF_DRAM_ACTIVE`, XID errors, temperature, power).
