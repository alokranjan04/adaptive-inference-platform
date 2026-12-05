# ADR-0006: FP8 on H100, AWQ INT4 on A100, gated by evals

- **Status:** Accepted · **Date:** 2026-12-05
- **Amended by:** [ADR-0016](0016-local-only-deployment-target.md) — for the current build this applies to the production target only; the laptop deployment is described in the [local deployment profile](../../11-delivery/local-deployment-profile.md).

## Decision
Default precision: FP8 weights + FP8 KV cache on H100; AWQ INT4 weights on A100/L40S. BF16 is the reference for evals. Every quantised variant is a separate model version and passes all eval gates (FR-SRV-004).

## Consequences
+ About half the memory, more KV room, faster decode.
− Task-specific quality loss; caught by gates.

## Revisit when
Eval gates show a task-level drop > 1 point for a quantised variant.
