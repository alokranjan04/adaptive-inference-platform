# Component Spec: Router

**Status:** Draft v0.1 · **Phase:** 2 (static), 3 (bandit) · **Requirements:** FR-RTR-001..011 · **ADRs:** 0004, 0005

## 1. Purpose

Choose, per request, which arm answers so that expected reward (quality minus weighted cost and latency) is maximised, subject to hard rules and a per-tenant quality floor. Log enough to evaluate any future policy offline.

## 2. Interface

```python
class Router(Protocol):
    def decide(self, ctx: RoutingContext) -> RoutingDecision: ...

@dataclass(frozen=True)
class RoutingContext:
    tenant: TenantConfig          # λ, μ, exploration_cap, regulated
    task: TaskConfig              # family, workload, tier, quality_floor, data_class
    features: FeatureVector       # §4
    requested_model: str          # auto | auto-fast | auto-quality | <arm>
    needs_tools: bool
    needs_json_schema: bool
    est_prompt_tokens: int
    max_tokens: int
    rng_seed: int                 # derived from request_id, for reproducible sampling

@dataclass(frozen=True)
class RoutingDecision:
    arm_order: list[str]          # chosen arm first, then cascade fallbacks
    probabilities: dict[str, float]
    propensity: float
    explored: bool
    policy_id: str
    policy_version: str
    rules_applied: list[str]
    scores: dict[str, float]
    decision_ms: float
```

`decide` is synchronous, CPU-only, allocation-light, and MUST NOT do I/O.

## 3. Decision procedure

```
1. candidates = arms enabled for tenant ∩ arms with capability (tools, json_schema, context ≥ prompt+max_tokens)
2. apply hard rules in order (FR-RTR-002):
   a. routing_pins (priority asc): pinned_arm → candidates = {pinned_arm}; excluded_arms → remove
   b. data_class = restricted → remove external_api arms unless tenant pii_mode allows
   c. remove arms with breaker state = open
   d. remove arms whose online quality for (task_family) is below task.quality_floor
      (from quality_daily, refreshed hourly; arms without data for the family are allowed
       only if they passed the family's offline eval gate)
   e. requested_model = concrete arm → candidates ∩ {arm}
   f. if candidates empty → fall back to the global safe arm (frontier) unless pinned; else 503
3. if |candidates| = 1 → probability 1, done
4. policy = active policy for task.workload (static or learned); compute scores and probabilities
5. apply exploration cap: probabilities = (1−ε)·greedy + ε·uniform_over_candidates_above_floor,
   ε = min(policy ε, tenant.exploration_cap); ε = 0 if tenant.regulated
6. sample chosen arm using rng_seed; propensity = probabilities[chosen]
7. arm_order = [chosen] + fallback order (static table or by descending expected quality)
```

Virtual models: `auto-fast` multiplies μ by 3; `auto-quality` removes arms whose offline quality for the family is more than 0.5 points below frontier.

## 4. Features (feature set `fs-1`)

| Feature | Type | Source | Notes |
|---------|------|--------|-------|
| `emb_pca_k` | float × 32 | Prompt embedding projected with a fitted PCA (per embedder version) | Keeps linear models small |
| `log_prompt_tokens` | float | Estimator | |
| `log_max_tokens` | float | Effective | |
| `turns` | int (capped 20) | Messages | Conversation depth |
| `has_system_prompt` | bool | Messages | |
| `has_tools` | bool | Request | |
| `json_schema` | bool | Request | |
| `workload_onehot` | one-hot × 9 | Task | For shared policies |
| `task_family_hash` | hashed one-hot × 64 | Task | |
| `tenant_hash` | hashed one-hot × 32 | Tenant | Lets policy learn tenant-specific effects |
| `hour_of_day_sin/cos` | float × 2 | Clock | Load patterns |
| `slm_queue_ratio` | float | Endpoint picker gauges | Current SLM pool queue / target |
| `lang_non_en` | bool | Fast language ID | |
| `code_ratio` | float | Regex heuristic | |

Feature extraction ≤ 2 ms p95 (excluding embedding). Feature set changes require a new `feature_set_ver` and a new policy.

## 5. Reward

Per request, computed nightly (see [event schemas §9](../03-data/event-schemas.md#9-reward-derivation-goldrouter_ope_dataset)):

```
reward = quality − λ · cost_norm − μ · latency_penalty
```

| Term | Range | Definition |
|------|-------|------------|
| `quality` | [0,1] | Weighted mix of judge score, explicit feedback, schema validity, minus retry penalty. Weights per workload in `reward_config` (versioned with the policy). |
| `cost_norm` | [0,2] | Cost of all attempts (including cascade escalations, FR-RTR-010) ÷ cost of the same tokens on frontier |
| `latency_penalty` | [0,3] | `max(0, ttft/slo − 1)` |
| λ, μ | tenant | Default λ = 0.5, μ = 0.1 |

Default quality weights:

| Workload | judge | feedback | schema | retry penalty |
|----------|-------|----------|--------|---------------|
| chat | 0.6 | 0.4 | – | 0.2 |
| rag | 0.5 (groundedness-weighted rubric) | 0.3 | – | 0.2 |
| extraction | 0.3 | 0.2 | 0.5 | 0.1 |
| classification | 0.4 | 0.2 | 0.4 | 0.1 |
| coding_agent | 0.4 | 0.3 (task success) | 0.3 (tests pass) | 0.2 |

## 6. Policies

### 6.1 Static (phase 2)

Lookup in `static_table` by (task_family, workload) with `*` wildcards; deterministic (probability 1 to chosen arm, but 2% uniform exploration MAY be enabled for non-regulated tenants to collect OPE data — default ON in phase 2 so phase 3 has logged propensities).

### 6.2 LinUCB (phase 3 default)

Disjoint LinUCB per arm with ridge regression on reward:

```
For each arm a:  A_a = I·α_reg + Σ x xᵀ,   b_a = Σ r x,   θ_a = A_a⁻¹ b_a
score_a(x)      = θ_aᵀ x + α · sqrt(xᵀ A_a⁻¹ x)
greedy          = argmax_a score_a
```

- α (exploration width) per workload, default 0.5; α_reg = 1.0.
- Probabilities for logging: softmax over scores with temperature τ = 0.05, then mixed with ε-uniform (§3 step 5). The *logged* propensity is the probability actually used for sampling.
- Parameters updated by the nearline updater every 15 min from rewards that have matured (delayed-reward window: rewards available within 24 h; unmatured requests excluded), published as a new policy version (ADR-0005).

### 6.3 Thompson sampling (alternative)

Bayesian linear regression per arm (Gaussian prior, known noise σ² estimated from data); sample θ̃_a, choose argmax. Propensities estimated by Monte Carlo (200 samples) at decision time — cost checked against the 10 ms budget; if exceeded, use LinUCB.

### 6.4 Neural reward model (later)

Small MLP (ONNX, < 5 MB) trained offline on `router_ope_dataset` to predict reward per arm; decision = argmax with ε-greedy exploration. Must beat LinUCB in OPE.

## 7. Offline policy evaluation (FR-RTR-007)

Run by `sopi-ope` job on `gold.router_ope_dataset` (last 14 days, min 20k decisions per workload):

| Estimator | Formula (per decision i, target policy π, logging μ) |
|-----------|------------------------------------------------------|
| IPS | `V = mean( π(a_i|x_i)/μ(a_i|x_i) · r_i )` |
| SNIPS | `Σ w_i r_i / Σ w_i`, `w_i = π/μ` |
| DR | `mean( q̂(x_i, π) + w_i · (r_i − q̂(x_i, a_i)) )` with q̂ a reward model fit on held-out folds |

Report: value estimates with 95% bootstrap CIs (1,000 resamples), effective sample size, max importance weight, and per-arm traffic share. **Promotion rule:** DR quality component non-inferior (CI lower bound of Δquality ≥ −0.01) AND DR cost component lower (CI upper bound of Δcost < 0) AND ESS ≥ 1,000 AND no tenant floor violation in counterfactual traffic. Then online A/B against current policy (Gate 3) for ≥ 7 days.

## 8. Safety rails summary

- Hard rules first; learned policy can only choose among allowed arms.
- Exploration ≤ 5%, zero for regulated tenants, never below the quality floor.
- Online monitor: if SLM online judge score for a family drops > 0.03 below its offline golden-set score for 2 h, exclude the SLM for that family (automatic pin, reason `quality_drift`) and page ML on-call (ALR-RTR-02).
- Kill switch: `feature_flags.router_learned_enabled = false` → static policy within 60 s.

## 9. Telemetry

`sopi_router_decisions_total{workload,arm,explored}`, `sopi_router_decision_seconds`, `sopi_router_rule_hits_total{rule}`, `sopi_router_policy_version{workload}` (info gauge), `sopi_router_propensity` (histogram), `sopi_router_candidates` (histogram). Dashboard "Router" shows traffic share per arm, regret proxy (reward vs best-arm estimate), and floor violations.

## 10. Tests (summary)

Unit: rule ordering, capability filters, probabilities sum to 1, regulated ⇒ ε = 0, deterministic sampling with seed. Simulation: synthetic environment with known reward functions — LinUCB regret sub-linear, converges to best arm within N steps (TC-RTR-020..024). OPE: estimator unit tests against analytically known values (TC-RTR-030..033).
