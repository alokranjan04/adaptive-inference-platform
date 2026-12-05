# ADR-0003: Model topology — 8B + multi-LoRA, 70B mid, frontier fallback

- **Status:** Accepted · **Date:** 2026-12-05
- **Amended by:** [ADR-0016](0016-local-only-deployment-target.md) — for the current build this applies to the production target only; the laptop deployment is described in the [local deployment profile](../../11-delivery/local-deployment-profile.md).

## Context
70–80% of enterprise traffic is short, structured and repetitive. One base model with task adapters is cheap to train and swap.

## Decision
Arms: `slm` (~8B base + per-task/tenant LoRA adapters), `mid` (~70B), `frontier` (one or more API providers). Same model family for SLM and mid where licences allow (shared tokenizer, simpler distillation). Base models must use GQA or better; KV bytes per token is a selection criterion next to quality and licence.

## Alternatives
One 70B for everything (higher cost per token, no adapter specialisation); frontier only (baseline).

## Consequences
+ One base serving dozens of tenants is the biggest lever after routing.
− Adapter sprawl; mitigated by adapter registry, idle unload and a per-task adapter limit.

## Revisit when
Tasks diverge so far that adapters stop helping (EG gates fail across families), or an MoE mid model wins BM-2.
