# Component Spec: Learning Loop

**Status:** Draft v0.1 · **Phase:** 3 (judge, labels), 4 (training) · **Requirements:** FR-LRN-001..008 · **ADR:** 0011

## 1. Purpose

Make the small models good enough to take more traffic, every month, without leaking data or shipping regressions.

> **Current build (ADR-0016):** training runs on the RTX 4060 (QLoRA SFT/DPO on Qwen2.5-0.5B/1.5B, GRPO on 0.5B); the judge is `llama3.2` (3B) or `phi4-mini` via the owner's Ollama (a different family from the Qwen candidates); the lakehouse is SeaweedFS (S3) + delta-rs. Azure ML job specs are kept and validated, not run.

## 2. Pipeline stages

| # | Stage | Job | Schedule | Output |
|---|-------|-----|----------|--------|
| 1 | Ingest | Event Hubs → bronze (streaming) | continuous | bronze tables (lag ≤ 15 min p95) |
| 2 | Conform | bronze → silver join/dedupe | every 15 min | `silver.requests` |
| 3 | Sample | Stratified sampler per (task_family, arm, tenant) | hourly | judge queue |
| 4 | Judge | Judge worker (cross-family judge) | continuous | `silver.judge_labels` |
| 5 | Human review | Label tool queue (stratified 0.5% of judged, plus all judge/feedback disagreements) | daily | `silver.human_labels` |
| 6 | Build datasets | SFT examples, preference pairs, verifiable-reward prompts | weekly / on demand | gold tables |
| 7 | Snapshot | Filter (opt-in, DSAR, PII scan, dedupe, decontamination), freeze | per training round | `training-snapshots/<hash>` |
| 8 | Train | SFT → DPO and/or GRPO per task family | monthly round | candidate adapters in MLflow |
| 9 | Evaluate | Eval runner (EG-1..EG-6) | per candidate | eval runs |
| 10 | Release | Release controller: shadow → canary → bandit | per passing candidate | production adapter |
| 11 | Report | Round report (template) | per round | `eval-reports/round-<n>` |

## 3. Sampling (stage 3)

Default 2% of requests per task family per day, stratified to guarantee ≥ 200 judged items per (family, arm) per week. Oversample: cascade escalations (×5), negative feedback (×5), low-confidence (×3), new adapter versions in canary (×10).

## 4. Judge (stage 4, FR-LRN-003/004)

- Judge model family MUST differ from the candidate's family (e.g. a frontier model from another vendor when judging the open SLM family).
- Modes: **pairwise** (candidate vs frontier reference answer, both orders to cancel position bias; tie allowed) for win-rate; **pointwise** rubric (1–10 per criterion) for absolute quality.
- Rubrics versioned per workload: helpfulness, correctness, groundedness (RAG, against provided context), format adherence, safety.
- Length-bias control: rubric instructs to ignore length; monitor correlation between score and length difference; alert if Spearman ρ > 0.3.
- Calibration: monthly, 300 human-labelled items per workload; compute Cohen's κ (pairwise) and Spearman (pointwise). κ < 0.6 → judge version blocked for gates (FR-LRN-004) and the release controller freezes promotions for that workload.

## 5. Dataset construction (stage 6)

| Dataset | Source | Rule |
|---------|--------|------|
| SFT (distillation) | Requests routed to frontier (or cascaded to frontier) with judge score ≥ 8/10 and no negative feedback | Target = frontier answer; prompt = redacted prompt (or raw for opt-in tenants with raw retention, with PII re-masked consistently) |
| Preference (DPO) | Same prompt answered by ≥ 2 arms (shadow traffic, cascades, or offline regeneration) | chosen = higher pairwise judge (margin ≥ 0.2) agreeing with feedback if present; rejected = lower |
| GRPO prompts | Tasks with verifiable rewards | Store prompt + verifier spec (JSON schema, SQL DB fixture, gold fields, unit tests) |

Mix per round: ≤ 30% of examples from any single tenant; replay 20% of previous rounds' data to limit forgetting.

## 6. Training (stage 8)

| Method | Library | Defaults (starting points, tuned per family) |
|--------|---------|-----------------------------------------------|
| SFT LoRA | TRL `SFTTrainer` + PEFT | r=16, α=32, dropout 0.05, lr 2e-4, cosine, 2 epochs, max len 4k, packing |
| QLoRA (if memory-bound) | bitsandbytes NF4 | same |
| DPO | TRL `DPOTrainer` | β=0.1, lr 5e-6, 1 epoch, reference = SFT adapter |
| GRPO | TRL `GRPOTrainer` | group size 8, KL coeff 0.04, reward = verifier score ∈ [0,1] |

Compute: Azure ML jobs on spot ND H100 v5 (`gpu-spot` pool or AML low-priority cluster). Checkpoint every 200 steps. Seeds fixed and recorded.

## 7. Registration (FR-LRN-006)

MLflow run logs: params, metrics, `data_snapshot_hash`, `code_commit`, `base_model_sha256`, `trl/peft/vllm` versions, training curves, eval report link. Registered model name `adapter/<family>/<tenant|shared>`, stage `candidate`, model card generated from the [template](../10-governance/templates/model-card.md).

## 8. Guarantees

| Guarantee | Enforcement | Test |
|-----------|-------------|------|
| Only opt-in tenants' data (FR-LRN-002) | Dataset builder joins `tenants.training_opt_in` at snapshot time; CI check re-verifies every row's tenant | TC-LRN-001 |
| No PII (FR-LRN-007) | Presidio scan of 100% of snapshot text; threshold 0 high-risk entities, ≤ 0.1% low-risk placeholders-misses | TC-LRN-002 |
| DSAR honoured | Snapshot filter excludes deletion_requests subjects | TC-LRN-003 |
| No golden-set contamination | 13-gram overlap filter vs all golden sets | TC-LRN-004 |
| Reproducible | Snapshot hash + commit + seeds → retrain within ±0.5 pt on golden set | TC-LRN-005 |

## 9. Round success (Gate 4)

A round succeeds when, for at least one task family: judge win-rate vs frontier improves (or SLM share rises) with no regression on any gate; Gate 4 requires two consecutive successful monthly rounds.
