# ADR-0010: Terraform for Azure, Helm + Flux for cluster

- **Status:** Proposed · **Date:** 2026-12-05
- **Amended by:** [ADR-0016](0016-local-only-deployment-target.md) — for the current build this applies to the production target only; the laptop deployment is described in the [local deployment profile](../../11-delivery/local-deployment-profile.md).

## Decision
Terraform (azurerm provider, remote state in a locked storage account) for Azure resources; Helm charts per service in `deploy/charts`; Flux reconciles environments from `deploy/envs/<env>`. No `kubectl apply` in production (NFR-MNT-002).

## Alternatives
Bicep (Azure-native, less portable); Argo CD (equivalent; Flux is an AKS extension).

## Revisit when
Organisation standard mandates Bicep/Argo.
