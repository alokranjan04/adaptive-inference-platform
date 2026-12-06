# Performance Test and Benchmark Plan

| Field | Value |
|-------|-------|
| Status | Draft v0.1 |
| Owner | SRE Lead + ML Lead |
| Last updated | 2026-12-05 |

Two purposes: (1) **performance tests** that gate releases (TC-PERF-*), and (2) **benchmarks** BM-1..BM-5 that replace modelled assumptions with measured numbers.

> **Current build: local-only (ADR-0016).** Sections 1–4 describe the production-scale protocol. Section 5 is what actually runs now, scaled to the RTX 4060 laptop, with results labelled `LOCAL-MEASURED (RTX 4060)`.

## 1. Rules for credible numbers

1. Fix and record: hardware SKU, driver/CUDA, vLLM version (digest), model + quantisation, flags, trace file hash, client harness commit.
2. Report **goodput** (requests/s or tokens/s meeting SLO), not raw peak throughput.
3. At least 3 runs; report mean and 95% CI; discard warm-up (first 2 min).
4. Publish harness and configs in `bench/` with the results.
5. Every chart separates measured from modelled values.
6. Results registered in `bench/results/<BM-id>/<date>/` with a manifest; the cost model cites the run ID.
7. Every manifest carries a `scale` label: `LOCAL-MEASURED (RTX 4060)` or `MEASURED (<SKU>)`. Local results never replace H100 cost assumptions.

## 2. Workload traces

| Trace | Source | Shape |
|-------|--------|-------|
| `chat-mix` | ShareGPT-style conversations (public) | Input p50 400 / p95 2k tokens; output p50 250 / p95 900 |
| `rag-long` | Synthetic RAG with shared system prompt + 4–16k context | Heavy shared prefixes |
| `extract` | Synthetic invoices/forms → JSON schema | Short output, schema-constrained |
| `replay-prod` | Redacted production replay (staging only, phase 3+) | Real arrival process |

These load traces exercise serving behavior; they do not define the initial task-quality scope. Gate 1/2 quality evaluations use the three D-4 families in the [eval specification](../07-evals/eval-spec.md). A local benchmark must not be presented as production-scale capacity, availability, or cost evidence; see the [production-readiness plan](../11-delivery/production-readiness.md).

Arrival process: Poisson at target RPS; plus burst profile (3× for 5 min) and diurnal profile for soak.

## 3. Performance tests (release gates)

| ID | Test | Target | Env |
|----|------|--------|-----|
| TC-PERF-001 | Gateway overhead at 2,000 RPS/region (MockArm, zero model latency) | p95 ≤ 40 ms excl. external guardrail calls | staging |
| TC-PERF-002 | Cache-hit latency | p95 ≤ 60 ms end-to-end | staging |
| TC-PERF-003 | Gateway memory at 500 concurrent streams/pod | ≤ 1 GiB | staging |
| TC-PERF-004 | Interactive SLO at target load (chat-mix) | p95 TTFT ≤ 800 ms, p95 ITL ≤ 50 ms, error ≤ 0.1% | staging GPU |
| TC-PERF-005 | Standard SLO (rag-long, extract) | p95 TTFT ≤ 1.5 s, ITL ≤ 80 ms | staging GPU |
| TC-PERF-006 | Burst 3× for 5 min | No 5xx beyond admission 503s ≤ 1%; recovery ≤ 5 min | staging GPU |
| TC-PERF-007 | Soak 24 h diurnal | No memory growth > 10%; no SLO breach | staging |
| TC-PERF-008 | Stress to failure | Graceful degradation (503 + Retry-After), no crash loops | staging |
| TC-PERF-009 | Regression vs last release | Goodput and p95 within 5% | staging |

Tools: k6 with SSE extension for HTTP streaming metrics (TTFT, ITL per request); a Python async harness (`bench/loadgen`) using the OpenAI SDK for parity with clients.

## 4. Benchmarks BM-1..BM-5

| ID | Question | Method | Metrics | Replaces |
|----|----------|--------|---------|----------|
| BM-1 | Tokens per GPU-hour per serving config | Load-test vLLM with `chat-mix`, `rag-long`: FP8 vs BF16 (H100), AWQ vs BF16 (A100), prefix caching on/off, chunked prefill on/off, speculative on/off, LoRA count 1/8/16/32/64, max-num-seqs sweep | Goodput at SLO, p50/p95 TTFT and ITL, tokens/s/GPU, cost per 1M tokens (node price ÷ goodput tokens) | Fleet size, GPU cost, `w_in/w_out` weights |
| BM-2 | Cost/quality Pareto per task family | Run golden sets through SLM+adapter, SLM base, mid, frontier (and quantised variants) | Quality per family vs cost per item; share of families where SLM is non-inferior | Router share (`s`), static routing table, Gate 2 |
| BM-3 | Learned router vs static rules | Offline OPE on logged data, then online A/B (static = control) for ≥ 7 days | Cumulative regret vs oracle (offline), cost saved at equal quality (CI), floor violations | Router share over time, Gate 3 |
| BM-4 | Caching savings and risk | Sweep semantic thresholds 0.90–0.99 per task; prefix-cache hit rate with/without cache-aware routing | Hit rate, false-hit rate (judge-verified), TTFT reduction | Cache hit rate `h`, thresholds |
| BM-5 | Does the RL loop compound? | Monthly SFT/DPO/GRPO rounds; fixed golden sets | Judge win-rate vs frontier per round; SLM traffic share per round; regressions caught by gates | Steady-state share (85%), Gate 4 |

### 4.1 BM-1 protocol (example)

1. Deploy model with config C on a dedicated node (no other tenants).
2. For RPS in a ladder (e.g. 1, 2, 4, 8, … until SLO breach): run 10 min after 2 min warm-up.
3. Record per-request TTFT, ITL, E2E; vLLM metrics; DCGM.
4. Goodput(C) = max RPS where p95 TTFT and p95 ITL meet the tier SLO and error < 0.1%.
5. Cost per 1M output tokens = node $/h ÷ (goodput tokens/s × 3600 / 1e6).
6. Repeat 3×; report CI.

### 4.2 Statistical methods

- Quality comparisons: paired bootstrap (10,000 resamples) over items; non-inferiority margin per family (default 1 point on task metric, 0.02 on win-rate).
- A/B: CUPED-adjusted difference in reward per request; sequential testing with alpha spending (O'Brien-Fleming) to allow early stop.

## 5. Local benchmark profile (RTX 4060 laptop, current build)

### 5.1 Fixed conditions (recorded in every manifest)

RTX 4060 Laptop 8 GB (driver version, free VRAM at start), i7-14700HX, 32 GB RAM, WSL2 kernel, Docker Desktop version, vLLM image digest, model + revision hash, flags, trace hash, laptop on AC power in "performance" mode, GPU temperature at start and end (thermal throttling invalidates a run if clocks drop > 15%). Close GPU-heavy desktop apps first.

### 5.2 Local traces

| Trace | Shape (scaled) |
|-------|----------------|
| `chat-mix-s` | Input p50 300 / p95 1.5k tokens; output p50 150 / p95 500 |
| `rag-long-s` | Shared 1k-token system prompt + 2–6k context; output ≤ 300 |
| `extract-s` | Short JSON-schema outputs (≤ 200 tokens) |

RPS ladder: 0.5, 1, 2, 4, 8, 16 (stop at SLO breach). 3 runs × 5 min after 1 min warm-up.

### 5.3 Local benchmarks

| ID | Question (scaled) | Configurations | Metrics | What it proves |
|----|-------------------|----------------|---------|----------------|
| BM-1L | Serving config effects on one consumer GPU | Qwen2.5-1.5B: BF16 vs AWQ INT4 vs FP8 (if the pinned vLLM supports it on Ada); prefix caching on/off; chunked prefill on/off; LoRA count 1/2/4/8; `max-num-seqs` 4–32; n-gram speculative on/off. Profile B: Qwen2.5-7B-AWQ at 4k context. Ollama 7B Q4 on CPU for reference. | Goodput at local SLO (§4 of the [local profile](../11-delivery/local-deployment-profile.md#4-local-acceptance-targets)), p50/p95 TTFT and ITL, tokens/s, VRAM used | Relative gains of each optimisation; local SLO capacity; `w_in/w_out` ratio on this hardware |
| BM-2L | Cost/quality Pareto with small models | Golden sets through Qwen2.5-0.5B, 1.5B base, 1.5B + task adapter, 7B Q4 (CPU) and 7B AWQ (GPU); optional real frontier if a key is added | Primary metric per family (absolute where gold labels exist: F1, exact match, SQL execution), judge win-rate vs the 7B, latency per item | Whether a small model plus adapter matches a 4–5× bigger model per family. **Local Gate 2:** 1.5B + adapter non-inferior to 7B on ≥ 3 families |
| BM-3L | Learned router vs static rules | Synthetic replay of mixed tasks with simulated feedback and local judge labels; OPE first, then an A/B on the replay | Reward, cost (price-book MODELLED), floor violations, regret vs oracle | Router logic and OPE work end to end. **Local Gate 3:** bandit beats static at equal quality on the replay |
| BM-4L | Caching savings and risk | Semantic thresholds 0.90–0.99 on paraphrase sets; prefix caching with and without EPP affinity using **two** Qwen2.5-0.5B vLLM replicas on the GPU (`--gpu-memory-utilization 0.35` each) | Hit rate, judge-verified false-hit rate, TTFT reduction | Threshold choices and cache-aware routing gains |
| BM-5L | Does the loop compound? | Two QLoRA rounds (SFT then DPO) on Qwen2.5-1.5B, or 0.5B if VRAM-bound; GRPO on 0.5B for one verifiable family (JSON extraction) | Golden-set score per round, share of replay traffic the router moves to `slm`, gate regressions caught, GPU-hours per round | The learning loop and its gates. **Local Gate 4:** 2 consecutive rounds with no regression |

### 5.4 Local performance tests

TC-PERF-001..003 and 006..009 run on the laptop against MockArm and the real `slm` arm with the local targets. TC-PERF-004/005 (production SLOs at fleet load) are deferred until a production-class environment exists; their local counterpart is BM-1L at the local SLO. The traceability matrix marks them `deferred (ADR-0016)`.
