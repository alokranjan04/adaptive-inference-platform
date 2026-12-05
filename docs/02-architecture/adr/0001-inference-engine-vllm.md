# ADR-0001: vLLM as the inference engine

- **Status:** Accepted · **Date:** 2026-12-05 · **Deciders:** Platform Eng Lead, ML Lead

## Context
Self-hosted arms need high tokens per GPU-hour, many LoRA adapters on one base, an OpenAI-compatible server, prefix caching and chunked prefill, and fast adoption of new open models.

## Decision
Use vLLM (V1 engine) for all self-hosted serving, pinned to one minor version per release train. Upgrades follow the engine-upgrade runbook (RB-12) and must pass BM-1 regression and the metric-name contract test (TC-OBS-004).

## Alternatives
| Option | Why not chosen |
|--------|----------------|
| SGLang | Strong for structured/agent workloads; smaller LoRA ecosystem at decision time. Re-evaluate for coding-agent workload. |
| TensorRT-LLM | Highest throughput for a single hot model, but build/compile per model and slower model onboarding. |
| TGI | Smaller feature set for multi-LoRA and scheduling. |

## Consequences
+ Broad model and LoRA support; OpenAI server; strong community.
− Fast-moving project: flags and metric names change between versions (risk R-7). Mitigated by pinning and contract tests.

## Revisit when
One model takes > 50% of GPU spend and TensorRT-LLM shows > 25% goodput gain in BM-1, or agent workloads dominate (SGLang).
