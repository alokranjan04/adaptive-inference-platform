# Architecture Decision Records

ADRs follow the [template](../../10-governance/templates/adr-template.md) (Michael Nygard format plus a "Revisit when" trigger). An ADR is immutable once `Accepted`; to change a decision, write a new ADR that supersedes it.

| ADR | Title | Status | Date |
|-----|-------|--------|------|
| [0001](0001-inference-engine-vllm.md) | vLLM as the inference engine | Accepted | 2026-12-05 |
| [0002](0002-orchestration-aks-keda-kueue.md) | AKS + KEDA + Kueue for orchestration; gateway-only mode supported | Accepted | 2026-12-05 |
| [0003](0003-model-topology.md) | Model topology: 8B + multi-LoRA, 70B mid, frontier fallback | Accepted | 2026-12-05 |
| [0004](0004-router-contextual-bandit.md) | Contextual bandit router (static rules first) | Accepted | 2026-12-05 |
| [0005](0005-router-in-process.md) | Router runs in-process in the gateway | Accepted | 2026-12-05 |
| [0006](0006-quantisation.md) | FP8 on H100, AWQ INT4 on A100, gated by evals | Accepted | 2026-12-05 |
| [0007](0007-semantic-cache-per-task.md) | Semantic cache per task, off by default for creative tasks | Accepted | 2026-12-05 |
| [0008](0008-control-plane-postgresql.md) | PostgreSQL for the control plane; Delta lakehouse for events | Accepted | 2026-12-05 |
| [0009](0009-service-language-python.md) | Python 3.12 + FastAPI for services | Accepted | 2026-12-05 |
| [0010](0010-iac-terraform-gitops-flux.md) | Terraform for Azure, Helm + Flux for cluster | Proposed | 2026-12-05 |
| [0011](0011-preference-tuning-dpo-grpo.md) | DPO first, GRPO for verifiable tasks | Accepted | 2026-12-05 |
| [0012](0012-capacity-reserved-spot-burst.md) | Reserved base + spot batch + frontier burst | Accepted | 2026-12-05 |
| [0013](0013-regions-active-active.md) | Two regions active-active | Accepted | 2026-12-05 |
| [0014](0014-no-pd-disaggregation-day-one.md) | No prefill/decode disaggregation on day one | Accepted | 2026-12-05 |
| [0015](0015-event-bus-event-hubs.md) | Event Hubs (Kafka API) as the event bus | Proposed | 2026-12-05 |
| [0016](0016-local-only-deployment-target.md) | Local-only, zero-cost deployment target for the build | Accepted | 2026-12-06 |
