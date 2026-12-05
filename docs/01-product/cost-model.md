# Cost Model

| Field | Value |
|-------|-------|
| Status | Draft v0.1 |
| Owner | FinOps (interim: Alok Ranjan) |
| Label | **ALL FIGURES MODELLED** until replaced by a benchmark result (`BM-n`, run date) |
| Last updated | 2026-12-05 |

## 1. Purpose

Defines how the platform computes (a) the modelled business case and (b) the live cost of every request. Section 2 to 5 is the business case; section 6 is the runtime cost specification the code must implement.

## 2. Formula

For a month with baseline frontier bill `B` (all traffic on frontier APIs):

```
cost_platform = B × (1 − h) × (1 − s)        # residual frontier spend
              + N × P_node × 730              # reserved GPU nodes (hours/month)
              + O                             # platform overhead
savings       = 1 − cost_platform / B
```

| Symbol | Meaning |
|--------|---------|
| `h` | Share of requests answered from exact or semantic cache |
| `s` | Share of the remaining requests routed to self-hosted arms |
| `N` | Reserved 8×H100 nodes across both regions |
| `P_node` | Reserved hourly price per node |
| `O` | Fixed platform overhead per month |

Simplification: cache hits and self-hosted requests are assumed to have the same token mix as the average request. BM-2 and BM-4 replace this with per-task numbers.

## 3. Assumptions

| Input | Value | Basis | Replaced by |
|-------|-------|-------|-------------|
| Monthly volume | 100B tokens (80B in, 20B out) | Mid-size enterprise; placeholder | Production telemetry |
| Frontier price | $5 / 1M input, $15 / 1M output | Placeholder; replace with contract rates (OQ-2) | Price book |
| Cache hit rate `h` | 15% | Conservative for FAQ/classification/extraction | BM-4 |
| Router share `s` | 70% (phase 2), 85% (steady state) | Share passing quality floor | BM-2, BM-3, BM-5 |
| GPU node | 8× H100 (ND96isr H100 v5), East US: $98.32/h on demand, ~$62.93/h 1-yr reserved, ~$18.17/h spot | Design doc sources, checked 2026-11-17 | Azure price sheet at purchase |
| Fleet `N` | 3 nodes (phase 2), 4 (steady state), across 2 regions | 2× peak-to-average, active-active | BM-1 |
| Overhead `O` | $25k / month | AKS, Redis, AI Search, storage, monitoring, monthly spot fine-tuning | Actual invoices |

## 4. Results at 100B tokens / month (MODELLED)

| Scenario | Frontier residual | GPU | Overhead | Total | Savings vs baseline |
|----------|-------------------|-----|----------|-------|---------------------|
| Baseline (frontier only) | $700.0k | – | – | **$700.0k** | – |
| Phase 2 (`h`=15%, `s`=70%, N=3) | $178.5k | $137.8k | $25.0k | **$341.3k** | **51%** |
| Steady state (`h`=15%, `s`=85%, N=4) | $89.3k | $183.8k | $25.0k | **$298.1k** | **57%** |

Arithmetic: baseline = 80,000 × $5 + 20,000 × $15 (per 1M) = $400k + $300k. GPU = N × $62.93 × 730.

## 5. Scale sensitivity and break-even (MODELLED)

The two-region GPU fleet has a fixed floor (minimum 2 reserved nodes for active-active), so savings fall with volume.

| Volume | Baseline | Phase-2 shares, N=2 | Steady-state shares, N=2 |
|--------|----------|---------------------|--------------------------|
| 30B tokens | $210.0k | $170.5k (19%) | $143.7k (32%) |
| 50B tokens | $350.0k | $206.2k (41%) | $161.5k (54%) |
| 100B tokens | $700.0k | $341.3k (51%, N=3) | $298.1k (57%, N=4) |

> **Reconciliation note.** The source design doc quotes "about 24% at 30B tokens". This recomputation gives 19% to 32% at N=2 depending on router share. The difference is the fleet size assumed at 30B. Resolve in BM-1 by measuring goodput per node; until then quote the range.

**Break-even** (savings > 0) requires `B × [1 − (1 − h)(1 − s)] > N × P_node × 730 + O`. With N=2, `h`=15%:

- `s`=70%: B > $157k/month ≈ 22B tokens at the blended $7/1M.
- `s`=85%: B > $134k/month ≈ 19B tokens.

Below break-even the platform runs as **gateway + cache + router over APIs only** (phase 1 configuration), which is a supported deployment mode (ADR-0002).

Upside not counted: batch revenue at a discounted tenant rate, spot capacity for batch and training, and interactive-pool reuse at night.

## 6. Runtime cost specification (implemented by the gateway and usage pipeline)

### 6.1 Price book

A versioned table `price_book` (see [data model](../03-data/data-model.md#33-models-arms-and-pricing)) stores per arm and model version:

- `input_per_mtok_usd`, `output_per_mtok_usd`, `cached_input_per_mtok_usd` for API arms (from contract).
- `node_hour_usd`, `pricing_basis` (`reserved`/`on_demand`/`spot`) for self-hosted pools.

The gateway reads the price book version active at request time and records `price_book_version` on every usage event so historical costs are reproducible.

### 6.2 Per-request cost

| Arm type | Formula | Label |
|----------|---------|-------|
| Frontier API | `in_tok × in_price + out_tok × out_price + cached_in_tok × cached_price` (per 1M) | `direct` |
| Self-hosted (online estimate) | `(in_tok × w_in + out_tok × w_out) × rate_per_weighted_token(pool, hour)` where rate is the previous hour's pool cost / weighted tokens served | `allocated_estimate` |
| Self-hosted (settled, daily) | Pool GPU-seconds × node price allocated by weighted token share per tenant/task | `allocated_settled` |
| Cache hit | Embedding + Redis cost amortised (fixed small constant from price book) | `allocated_estimate` |
| Batch | Batch rate from tenant contract | `direct` |

Weights default to `w_in = 1`, `w_out = 4` (decode is more expensive per token than prefill); replaced by BM-1 measurements.

### 6.3 Normalised cost for the router reward

`cost_norm = request_cost / frontier_cost_same_tokens`, clipped to [0, 2]. This keeps λ comparable across tenants and tasks.

### 6.4 Reporting

- `X-Sopi-Cost-Usd` response header = online estimate.
- Daily `usage_daily` aggregates use settled costs.
- Every chart and report MUST label figures as `direct`, `allocated` or `MODELLED`.

## 7. Cost of the current build (local-only, ADR-0016)

| Item | Cost |
|------|------|
| Cloud infrastructure | **$0** — nothing deployed to Azure. The subscription keeps a `sopi-monthly-50` budget alert as a safety net. |
| Frontier arm | $0 with the MockArm "frontier" profile; real API spend only if the owner adds a key (then priced through the price book like production) |
| Self-hosted arms | Laptop hardware; no allocation |

Labels used from now on:

| Label | Meaning |
|-------|---------|
| `MODELLED` | Derived from the assumptions in §3 (all business-case numbers) |
| `LOCAL-MEASURED (RTX 4060)` | Measured on the laptop. Valid for **relative** effects (prefix-cache gain, LoRA count, router savings vs static rules, cache hit rates on synthetic traffic). Not valid as H100 throughput or cost evidence. |
| `MEASURED` | Measured on production-class hardware. None yet. |

The runtime cost specification (§6) is implemented unchanged. Locally, the price book holds the **production** prices (frontier contract placeholders, H100 node rates) so that `X-Sopi-Cost-Usd`, savings dashboards and the router reward behave as they would in production, labelled `MODELLED`.
