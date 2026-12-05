# ADR-0002: AKS + KEDA + Kueue; gateway-only mode supported

- **Status:** Accepted · **Date:** 2026-12-05
- **Amended by:** [ADR-0016](0016-local-only-deployment-target.md) — for the current build this applies to the production target only; the laptop deployment is described in the [local deployment profile](../../11-delivery/local-deployment-profile.md).

## Context
We need control of GPU packing, multi-LoRA, cache-aware routing and spot batch. Managed endpoints simplify operations but hide these levers.

## Decision
Run all services on AKS. KEDA scales vLLM on Prometheus metrics; Kueue schedules batch and training workloads; AKS cluster autoscaler or Node Auto-Provisioning manages nodes. The platform MUST also run in **gateway-only mode** (no GPU pools; all arms are APIs) for low-volume deployments and phase 1.

## Alternatives
Azure ML managed online endpoints (less control of packing and routing); Azure Container Apps serverless GPU (limited GPU SKUs and control).

## Consequences
+ Full control, portable to other Kubernetes.
− Higher operational load (on-call for GPUs). Mitigated by runbooks and managed state services.

## Revisit when
Team is ≤ 2 engineers with low traffic, or traffic is below break-even (cost model §5).
