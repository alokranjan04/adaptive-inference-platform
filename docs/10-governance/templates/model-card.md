# Model Card: <artefact name>@<version>

| Field | Value |
|-------|-------|
| Artefact kind | base_model / adapter / quantised_variant / router_policy / judge |
| Owner | |
| Risk tier | High / Medium / Low |
| Registry | MLflow run `<id>`, sha256 `<hash>` |
| Base model / parent | |
| Licence and obligations | |
| Status / stage | |
| Last review | YYYY-MM-DD |

## Intended use
Task families, workloads, tenants (shared or tenant-specific). Out-of-scope uses.

## Training data
Snapshot hash, date range, tenants (count, max share), size, filters applied (opt-in, PII scan, DSAR, dedupe, decontamination), known gaps.

## Training procedure
Method (SFT/DPO/GRPO), hyperparameters, compute (GPU-hours), seeds, code commit.

## Evaluation
Link to eval report. Table of gate results (EG-1..EG-10) with CIs; slice results (language, difficulty); comparison to frontier and previous version.

## Safety
EG-4 results; known failure modes; guardrail dependencies.

## Operational characteristics
Latency (p50/p95 TTFT, ITL) on reference hardware, memory, KV bytes/token, cost per 1M tokens (measured, BM run ID).

## Limitations and risks
Known weaknesses, biases, conditions where quality drops.

## Monitoring
Online metrics and thresholds; rollback criteria.

## Approvals
| Role | Name | Date |
|------|------|------|
