# Performance Test and Benchmark Plan

| Field | Value |
|-------|-------|
| Status | Draft v0.1 |
| Owner | SRE Lead + ML Lead |
| Last updated | 2026-12-05 |

Two purposes: (1) **performance tests** that gate releases (TC-PERF-*), and (2) **benchmarks** BM-1..BM-5 that replace modelled assumptions with measured numbers.

## 1. Rules for credible numbers

1. Fix and record: hardware SKU, driver/CUDA, vLLM version (digest), model + quantisation, flags, trace file hash, client harness commit.
2. Report **goodput** (requests/s or tokens/s meeting SLO), not raw peak throughput.
3. At least 3 runs; report mean and 95% CI; discard warm-up (first 2 min).
4. Publish harness and configs in `bench/` with the results.
5. Every chart separates measured from modelled values.
6. Results registered in `bench/results/<BM-id>/<date>/` with a manifest; the cost model cites the run ID.

## 2. Workload traces

| Trace | Source | Shape |
|-------|--------|-------|
| `chat-mix` | ShareGPT-style conversations (public) | Input p50 400 / p95 2k tokens; output p50 250 / p95 900 |
| `rag-long` | Synthetic RAG with shared system prompt + 4–16k context | Heavy shared prefixes |
| `extract` | Synthetic invoices/forms → JSON schema | Short output, schema-constrained |
| `replay-prod` | Redacted production replay (staging only, phase 3+) | Real arrival process |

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
