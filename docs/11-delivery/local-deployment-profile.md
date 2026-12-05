# Local Deployment Profile (zero cost)

| Field | Value |
|-------|-------|
| Status | Draft v0.2 (owner's existing Ollama models and free port block, 2026-12-06) |
| Decision | [ADR-0016](../02-architecture/adr/0016-local-only-deployment-target.md) |
| Machine | Acer Predator PHN16-72 · i7-14700HX (20C/28T) · 32 GB RAM · RTX 4060 Laptop 8 GB VRAM · WSL2 Ubuntu · Docker Desktop · Ollama · ~316 GB free |
| Last updated | 2026-12-06 |

## 1. What runs where

```mermaid
flowchart TB
  subgraph win[Windows host]
    oll[Ollama on Windows 127.0.0.1:11434<br/>mid arm, judge, embeddings]
    sdk[Clients: OpenAI SDK, k6, eval runner]
  end
  subgraph wsl[WSL2 Ubuntu + Docker Desktop]
    subgraph compose[docker compose: stateful services]
      pg[(Postgres 16)]
      gwc[Gateway, Admin API, MockArm]
      rd[(Redis 8)]
      rp[[Redpanda]]
      mn[(SeaweedFS (S3))]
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

VRAM budget: 8,188 MiB total. On 2026-12-06 about **2.7 GB was already in use** (desktop plus the owner's `docling` GPU container), so plan for **~5.5 GB usable**. Only one sopi GPU model is resident at a time. Stop `docling` before GPU benchmarks and record free VRAM in each benchmark manifest.

The owner already has these Ollama models, so the build reuses them instead of downloading new ones:

| Arm | Production (specified) | Local default ("profile A") | Where | Approx. footprint |
|-----|------------------------|-----------------------------|-------|-------------------|
| `slm` | ~8B + multi-LoRA, vLLM, A100/L40S | **Qwen2.5-1.5B-Instruct** (BF16) + LoRA adapters, vLLM (needs a one-off Hugging Face download, ~3.1 GB) | GPU (WSL2 Docker) | ~3.1 GB weights + KV at `--gpu-memory-utilization 0.55`, `--max-model-len 8192`, `--max-loras 4 --max-lora-rank 16` |
| `mid` | ~70B, vLLM TP=4/8, H100 | **`qwen3.5:9b`** (already pulled) via Ollama, forced to CPU with `options.num_gpu = 0` so it never fights vLLM for VRAM | CPU (20 cores, 32 GB RAM) | ~6.6 GB RAM; expect single-digit tokens/s (to be measured) |
| `frontier` | Azure OpenAI / other APIs | **MockArm "frontier" profile** (deterministic, configurable quality/latency) (decision D-3) | Container | – |
| `embed` | Small encoder | **`nomic-embed-text`** (already pulled, 768-d) via Ollama `/api/embed`, behind the `Embedder` interface | CPU | ~0.3 GB |
| Judge | Cross-family frontier judge | **`llama3.2:latest`** (Llama 3.2 3B, already pulled); fallback **`phi4-mini`**. Both are a different family from the Qwen candidates (FR-LRN-003) | CPU, or GPU when vLLM is stopped | ~2–2.5 GB |
| Guardrails | Presidio + Azure AI Content Safety | Presidio + local classifiers + fake Content Safety | Containers | – |

Other models the owner has (`qwen3.6`, `qwen3.5-32k`, `gemma4`, `mistral:7b`, `llama3.2:1b`) are available as extra arms for BM-2 Pareto runs. They are not in the default profile.

**Profile B (benchmark time-share):** stop the `slm` container and `docling`, then load **Qwen2.5-7B-Instruct-AWQ** in vLLM (`--max-model-len 4096`, `--gpu-memory-utilization 0.8`) for BM-1 and BM-2 runs of the "mid" class on GPU. The `slm` arm then falls back to Ollama on CPU. The router sees this as the arm being unavailable (breaker/warming state), which also exercises the fallback path.

`slm` and `mid` are both Qwen-family, but Qwen2.5 and Qwen3.5 tokenizers are not guaranteed identical, so token accounting uses each arm's own tokenizer (ADR-0003 note). The judge is a different family. All weights are `safetensors` or GGUF from pinned revisions or Ollama digests, with SHA-256 recorded (FR-SRV-006).

### 2.1 Ollama endpoint: use 127.0.0.1, not localhost

Two Ollama servers share port 11434 on this laptop:

| Address | Server | Models |
|---------|--------|--------|
| `127.0.0.1:11434` (IPv4) | Ollama for Windows | all of the owner's models |
| `[::1]:11434` / `[::]:11434` (IPv6) | `ollama` container from the owner's docling/n8n project | `llama3.2`, `nomic-embed-text` only |

`localhost` can resolve to either. sopi therefore sets `SOPI_OLLAMA_URL=http://127.0.0.1:11434` for host processes. Containers reach the Windows Ollama through `http://host.docker.internal:11434` (checked by `python tasks.py doctor`). sopi never writes to the docling/n8n project's Ollama volume.

### 2.2 Port map (127.0.0.1 only)

The owner's other containers hold 5001 (docling), 5432 (Postgres, internal), 5678 (n8n), 6333 (Qdrant), 8080 (nginx) and 11434 (Ollama). sopi uses its own block **18000–18999**, all bound to `127.0.0.1`:

| Service | Port | Notes |
|---------|------|-------|
| vLLM `slm` arm | 18000 | compose profile `gpu`, off by default |
| Gateway (public API) | 18080 | `http://127.0.0.1:18080/v1` |
| Admin API | 18081 | `http://127.0.0.1:18081/admin/v1` |
| MockArm | 18090 | OpenAI-compatible, `vllm:*` metrics |
| Grafana | 18300 | |
| Loki | 18310 | |
| OTel Collector | 18317 (gRPC), 18318 (HTTP) | |
| SeaweedFS S3 | 18333 | object store + Delta lakehouse (MinIO no longer publishes images) |
| Redis 8 | 18379 | includes the Query Engine (vector search) |
| Postgres 16 | 18432 | sopi's own instance; the docling/n8n Postgres is untouched |
| MLflow | 18500 | |
| Jaeger UI | 18686 | |
| Prometheus | 18909 | |
| Redpanda (Kafka API) | 18092 | |

### 2.3 Vector store: Redis, not the existing Qdrant

The semantic cache uses Redis vector search as ADR-0007 specifies, in sopi's own Redis. The owner's Qdrant (6333) belongs to another project; sharing it would couple the two projects' data and lifecycles. Qdrant stays a documented alternative behind the `VectorIndex` interface, chosen only if Redis vector search fails BM-4.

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
| Azure PostgreSQL, Redis Enterprise, Event Hubs, ADLS/Blob, Azure ML MLflow | Postgres 16, Redis 8, Redpanda, SeaweedFS (S3) + delta-rs, MLflow server | High (same protocols) |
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

1. Docker Desktop running with the WSL2 backend and GPU support. Check: `docker run --rm --gpus all nvidia/cuda:12.6.0-base-ubuntu24.04 nvidia-smi` (passed 2026-12-06).
2. `.wslconfig` limits so Windows stays usable, for example `memory=20GB`, `processors=16`.
3. Python 3.12 and `uv` (present). `python -m venv .venv` (or `uv venv`), then `pip install -r requirements-dev.txt`. Runtime pins are in `requirements.txt`, generated from `requirements/base.in` by `python tasks.py lock`.
4. Later phases: install `kind`, `helm` and `k6`. `kubectl` is already present through Docker Desktop.
5. Ollama models: already present (`qwen3.5:9b`, `llama3.2`, `phi4-mini`, `nomic-embed-text`). Nothing to pull.
6. Hugging Face model cache on the Linux file system (`~/.cache/huggingface` inside WSL), not under `/mnt/c`, for load speed (needed from M2.2).
7. Task runner: `make <target>` in these docs is `python tasks.py <target>` on Windows (no `make` installed). Targets: `secrets`, `up`, `down`, `reset`, `smoke`, `doctor`, `test`, `lint`, `gen`, `check`, `lock`, `vllm-up`.

## 6. Cost

Cloud spend: **$0**. The Azure subscription keeps the `sopi-monthly-50` budget alert as a safety net. Electricity and hardware are out of scope. The business-case cost model stays `MODELLED` (cost model §3). Local runs add `LOCAL-MEASURED` evidence for relative effects only.
