# Component Specifications

Each spec uses the same sections: **Purpose · Requirements covered · Interfaces · Behaviour · Configuration · Failure modes · Telemetry · Open items.** Requirement IDs refer to the [PRD](../01-product/PRD.md).

| Component | Spec | Phase | Owner role |
|-----------|------|-------|------------|
| Gateway | [gateway.md](gateway.md) | 1 | Platform Eng |
| Router | [router.md](router.md) | 2 (static), 3 (bandit) | ML Eng |
| Caching + endpoint picker | [cache.md](cache.md) | 1 (exact/semantic), 3 (prefix-aware) | Platform Eng |
| Guardrails | [guardrails.md](guardrails.md) | 1 | Platform Eng + Security |
| Serving (vLLM) | [serving.md](serving.md) | 2 | Platform Eng |
| Autoscaling | [autoscaling.md](autoscaling.md) | 2 | SRE |
| Batch tier | [batch.md](batch.md) | 3 | Platform Eng |
| Learning loop | [learning-loop.md](learning-loop.md) | 3 (judge), 4 (training) | ML Eng |
| Release controller | [release-controller.md](release-controller.md) | 2 (freeze), 4 (canary) | ML Eng + SRE |
| Eval runner | [Eval spec](../07-evals/eval-spec.md) | 1 (golden sets), 2 (CI gates) | ML Eng |
