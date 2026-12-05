# Local Deployment Profile (zero cost)

| Field | Value |
|-------|-------|
| Status | Draft v0.1 |
| Decision | [ADR-0016](../02-architecture/adr/0016-local-only-deployment-target.md) |
| Machine | Acer Predator PHN16-72 · i7-14700HX (20C/28T) · 32 GB RAM · RTX 4060 Laptop 8 GB VRAM · WSL2 Ubuntu · Docker Desktop · Ollama · ~316 GB free |
| Last updated | 2026-12-06 |

## 1. What runs where

```mermaid
flowchart TB
  subgraph win[Windows host]
    oll[Ollama<br/>mid arm + judge on CPU]
    sdk[Clients: OpenAI SDK, k6, eval runner]
  end
  subgraph wsl[WSL2 Ubuntu + Docker Desktop]
    subgraph compose[docker compose: stateful services]
      pg[(Postgres 16)]
      rd[(Redis Stack)]
      rp[[Redpanda]]
      mn[(MinIO)]
      mlf[MLflow]
      obs[OTel Collector, Prometheus,<br/>Grafana, Jaeger, Loki]
    end
    vllm[vLLM container --gpus all<br/>slm arm: Qwen2.5-1.5B + LoRA]
    subgraph kind[kind cluster]
      gw[Gateway, Admin API, Embedder,<br/>Release controller, Judge worker]
      keda[KEDA + Kueue]
      mock[MockArm replicas<br/>vLLM-compatible metrics]
      epp[Endpoint picker]
    end
  end
  sdk --> gw
  gw --> vllm
  gw --> oll
  gw --> mock
  gw --> pg & rd & rp
  epp --> mock
  keda --> mock
```

Two run modes share the same code:

| Mode | Use | Command (planned) |
|------|-----|-------------------|
| **compose** | Daily development, unit/component/integration tests | `make up` (deps + services in docker compose) |
| **kind** | Kubernetes-specific behaviour: Helm charts, KEDA, Kueue, endpoint picker, rollouts, chaos | `make kind-up` (stateful deps stay in compose) |

## 2. Arm mapping (laptop ↔ production)

VRAM budget: 8,188 MiB total, ~1.5 GB used by the desktop, so **~6.5 GB usable**. Only one GPU model is resident at a time.

| Arm | Production (specified) | Local default ("profile A") | Where | Approx. footprint |
|-----|------------------------|-----------------------------|-------|-------------------|
| `slm` | ~8B + multi-LoRA, vLLM, A100/L40S | **Qwen2.5-1.5B-Instruct** (BF16) + LoRA adapters, vLLM | GPU (WSL2 Docker) | ~3.1 GB weights + ~1.5 GB KV at `--gpu-memory-utilization 0.6`, `--max-model-len 8192`, `--max-loras 4 --max-lora-rank 16` |
| `mid` | ~70B, vLLM TP=4/8, H100 | **Qwen2.5-7B-Instruct** Q4_K_M via Ollama | CPU (20 cores, 32 GB RAM) | ~4.7 GB RAM; expect single-digit to low-teens tokens/s (to be measured) |
| `frontier` | Azure OpenAI / other APIs | **MockArm "frontier" profile** (deterministic, configurable quality/latency); optional real API key if the owner provides one | Container | – |
| `embed` | Small encoder | bge-small-en-v1.5 (ONNX Runtime, CPU) | Container | ~130 MB |
| Judge | Cross-family frontier judge | **Llama-3.2-3B-Instruct** or **Gemma-2-2B-it** via Ollama, so it is a different family from the Qwen candidates (FR-LRN-003) | CPU, or GPU when vLLM is stopped | ~2–3 GB |
| Guardrails | Presidio + Azure AI Content Safety | Presidio + local classifiers + fake Content Safety | Containers | – |

**Profile B (benchmark time-share):** stop the `slm` container and load **Qwen2.5-7B-Instruct-AWQ** in vLLM (`--max-model-len 4096`, `--gpu-memory-utilization 0.85`) for BM-1 and BM-2 runs of the "mid" class on GPU. The `slm` arm then falls back to Ollama on CPU. The router sees this as the arm being unavailable (breaker/warming state), which also exercises the fallback path.

Model choices use one family (Qwen2.5) for `slm` and `mid` so they share a tokenizer (ADR-0003), and a different family for the judge. All weights are `safetensors` or GGUF from pinned revisions, with SHA-256 recorded (FR-SRV-006).

## 3. Production feature → local equivalent

| Production feature | Local equivalent | Fidelity |
|--------------------|------------------|----------|
| AKS + GPU node pools | kind (CPU) + vLLM container on the GPU | Medium: Kubernetes objects are real; GPU scheduling is not |
| KEDA on vLLM metrics | KEDA scaling MockArm deployments that export `vllm:*` metric names, driven by load tests | High for scaling logic; not for GPU cold start |
| Warm spare, cluster autoscaler | Placeholder pod and priority preemption in kind; node autoscaling not simulated | Partial |
| Gateway API Inference Extension EPP | EPP in kind over MockArm replicas plus one real vLLM replica | High for picking logic |
| Prefix caching, multi-LoRA, chunked prefill | Real, in vLLM on the RTX 4060 | High |
| FP8 / TP=4–8 on H100 | Config validated only (`helm template` + kubeconform); not run | Low |
| Batch tier on spot + Kueue | Kueue in kind with CPU/Mock workers; "spot eviction" = chaos pod-kill | High for logic |
| Azure PostgreSQL, Redis Enterprise, Event Hubs, ADLS/Blob, Azure ML MLflow | Postgres 16, Redis Stack, Redpanda, MinIO + delta-rs, MLflow server | High (same protocols) |
| Azure AI Content Safety | Local classifiers + fake service with the same interface | Medium |
| Entra ID | Local OIDC issuer (Keycloak or a mock JWKS) for token-auth tests; API keys primary | Medium |
| Front Door + two regions | Two gateway stacks ("region-a", "region-b") behind an Envoy proxy with health-based failover | Simulation only |
| Training on Azure ML (8B) | QLoRA SFT/DPO on Qwen2.5-0.5B/1.5B on the RTX 4060 (TRL + PEFT, 4-bit); GRPO on 0.5B with small groups | High for pipeline; small-model scale |
| Managed Prometheus/Grafana | Prometheus + Grafana containers, same dashboards-as-code | High |

## 4. Local acceptance targets

Production SLOs (NFR-PERF-001..005) apply to production hardware. On the laptop the same tests run against these local targets, labelled `LOCAL`:

| Test | Local target |
|------|--------------|
| Gateway overhead (MockArm, 200 RPS) | p95 ≤ 40 ms (same as prod; the gateway is hardware-independent enough to hold this) |
| Cache hit end-to-end | p95 ≤ 60 ms |
| `slm` on RTX 4060, 4 concurrent streams, 512-token prompts | p95 TTFT ≤ 800 ms, p95 ITL ≤ 50 ms (to be confirmed by local BM-1) |
| `mid` on CPU | Functional only; no latency SLO |
| Batch | 1,000-line job completes; checkpoint/resume works under pod kills |

## 5. Machine setup checklist (done once)

1. Docker Desktop running with the WSL2 backend and GPU support. Check: `docker run --rm --gpus all nvidia/cuda:12.6.0-base-ubuntu24.04 nvidia-smi`.
2. `.wslconfig` limits so Windows stays usable, for example `memory=20GB`, `processors=16`.
3. Install `kind`, `helm`, `k6` and `uv`. `kubectl` is already present through Docker Desktop.
4. Ollama models: `qwen2.5:7b-instruct-q4_K_M`, `llama3.2:3b` (judge).
5. Hugging Face model cache on the Linux file system (`~/.cache/huggingface` inside WSL), not under `/mnt/c`, for load speed.
6. Close GPU-heavy apps before GPU benchmarks; record free VRAM in each benchmark manifest.

## 6. Cost

Cloud spend: **$0**. The Azure subscription keeps the `sopi-monthly-50` budget alert as a safety net. Electricity and hardware are out of scope. The business-case cost model stays `MODELLED` (cost model §3). Local runs add `LOCAL-MEASURED` evidence for relative effects only.
