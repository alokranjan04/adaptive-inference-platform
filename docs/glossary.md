# Glossary

| Term | Meaning |
|------|---------|
| Adapter (LoRA) | Small set of low-rank weight deltas fine-tuned for a task, loaded on top of a base model at serving time |
| Admission control | Gateway check that rejects or queues work whose estimated KV-cache footprint would overload a pool |
| Arm | A model endpoint the router can choose (`slm`, `mid`, `frontier-*`) — term from multi-armed bandits |
| AWQ / GPTQ | Weight-only 4-bit quantisation methods |
| Bandit (contextual) | Online learning algorithm that picks an action per context and learns from the immediate reward |
| Cascade | Calling a cheaper arm first and escalating to a stronger arm when a check fails |
| Chunked prefill | Splitting a long prompt's prefill into chunks interleaved with other requests' decode steps |
| Continuous batching | Requests join and leave the running batch at every decode step |
| Cost_norm | Request cost divided by the cost of the same tokens on the frontier arm |
| DPO | Direct Preference Optimisation: fine-tuning on chosen/rejected pairs without a reward model |
| DR (doubly robust) | Off-policy estimator combining a reward model with importance weighting |
| Endpoint picker (EPP) | Component of the Gateway API Inference Extension that picks a model-server replica using model-aware signals |
| Error budget | 1 − SLO target; the allowed unreliability in a window |
| ESS | Effective sample size of importance-weighted data |
| FP8 | 8-bit floating-point format used for weights/activations/KV cache on H100-class GPUs |
| Frontier model | The strongest commercially available models via API |
| GQA | Grouped-query attention: several query heads share one KV head, shrinking the KV cache |
| Golden set | Versioned, human-reviewed evaluation dataset for a task family |
| Goodput | Throughput counting only requests that meet their SLO |
| GRPO | Group Relative Policy Optimisation: RL fine-tuning using group-normalised rewards, no critic |
| IPS / SNIPS | Inverse propensity scoring / self-normalised IPS off-policy estimators |
| ITL / TPOT | Inter-token latency / time per output token |
| KV cache | Stored attention keys and values for previous tokens, reused at each decode step |
| λ (lambda), μ (mu) | Per-tenant weights on cost and latency in the router reward |
| Lakehouse | ADLS + Delta tables in bronze (raw), silver (conformed), gold (curated) layers |
| LinUCB | Linear upper-confidence-bound contextual bandit algorithm |
| MODELLED | Label for figures derived from assumptions, not measured |
| OPE | Off-policy evaluation: estimating a new policy's value from data logged under another policy |
| PagedAttention | vLLM's block-based KV-cache memory manager |
| Prefill / decode | The prompt-processing phase (compute-bound) and the token-generation phase (memory-bandwidth-bound) |
| Prefix caching | Reusing KV blocks for identical prompt prefixes across requests |
| Propensity | Probability with which the logging policy chose the logged action |
| Quality floor | Minimum acceptable quality for a task (e.g. judge win-rate ≥ 0.48 vs frontier) |
| Semantic cache | Cache returning a stored answer for a prompt whose embedding is close enough to a previous one |
| SFT | Supervised fine-tuning |
| Shadow traffic | Copies of live requests sent to a candidate whose outputs are evaluated but not returned |
| SLM | Small language model (~8B here) |
| TTFT | Time to first token |
| Win-rate | Share of pairwise judge comparisons the candidate wins (ties count half) |
