# ADR-0011: DPO first, GRPO for verifiable tasks

- **Status:** Accepted · **Date:** 2026-12-05

## Decision
SFT (LoRA/QLoRA) distils frontier answers into task adapters. DPO on chosen/rejected pairs from judge scores and feedback. GRPO only where a verifiable reward exists (JSON schema validity, SQL execution, extraction F1, unit tests). Library: Hugging Face TRL + PEFT on Azure ML.

## Alternatives
PPO with a learned reward model (more unstable and costly; only if fine control of a learned reward is needed).

## Consequences
Reward hacking risk with LLM judges: cross-family judge, monthly human calibration, length/style drift monitors.
