# ADR-0016: Local-only, zero-cost deployment target for the build

- **Status:** Accepted · **Date:** 2026-12-06 · **Decider:** Product Owner (Alok Ranjan)
- **Affects:** ADR-0002, ADR-0003, ADR-0010, ADR-0012, ADR-0013; NFR-REL-001, NFR-SCAL-002; build plan phases 2–4

## Context
The owner wants the platform built and run with no cloud spend. The development machine is an Acer Predator PHN16-72: Intel i7-14700HX (20 cores, 28 threads), 32 GB RAM, NVIDIA RTX 4060 Laptop GPU with 8 GB VRAM (about 1.5 GB used by the desktop), WSL2 Ubuntu, Docker Desktop, Ollama, about 316 GB free disk. An Azure pay-as-you-go subscription exists, with zero GPU quota and a $50/month budget alert, but will not be used.

## Decision
1. **All environments run on the laptop.** `local` and `ci` are the only deployed environments. `dev`, `staging` and `prod` on Azure are **specified, validated and not deployed**.
2. **Same architecture, smaller arms.** The arm roles stay (`slm`, `mid`, `frontier`), mapped to models that fit the laptop. See the [local deployment profile](../../11-delivery/local-deployment-profile.md).
3. **GPU serving outside Kubernetes.** vLLM runs in a Docker container with GPU access under WSL2. Kubernetes runs in kind for KEDA, Kueue, Helm charts and the endpoint picker. vLLM-dependent behaviour inside the cluster (autoscaling, endpoint picking) is tested against MockArm replicas that export vLLM-compatible metrics. A GPU-enabled kind node is a stretch goal.
4. **Azure artefacts stay first-class.** Terraform, Helm prod values, Flux layouts, Azure Policy and dashboards are written and checked in CI (`terraform validate`, `tflint`, `checkov`, `helm lint`, `kubeconform`). Nothing is applied.
5. **Numbers.** Local benchmarks are labelled `LOCAL-MEASURED (RTX 4060)`. They validate method and relative effects such as prefix-cache gains, LoRA count and router savings. They do not replace H100 cost assumptions, which stay `MODELLED`.

## Alternatives
| Option | Why not chosen |
|--------|----------------|
| Azure dev cluster with spot GPU | Costs money; the subscription has no GPU quota |
| Free notebook GPUs (Kaggle/Colab) for 7–8B benchmarks | Optional later for BM-1/BM-2 numbers on bigger models; not needed to build the platform |
| CPU-only (Ollama) for everything | The laptop has a usable NVIDIA GPU; vLLM on GPU exercises the real engine (PagedAttention, prefix caching, multi-LoRA) |

## Consequences
+ Zero cloud cost. Fast iteration. Every component is real except managed Azure services and the 8B/70B scale.
− Multi-region (NFR-REL-001), H100-specific features (FP8, TP=4/8) and fleet-scale autoscaling are verified only by simulation and config validation.
− 8 GB VRAM fits one GPU model at a time. The `mid` arm runs on CPU through Ollama, or the GPU is time-shared for benchmark runs.

## Revisit when
The owner wants measured cloud numbers or a live demo endpoint. Then deploy `dev` from the existing Terraform after a GPU quota request, within the budget alert.
