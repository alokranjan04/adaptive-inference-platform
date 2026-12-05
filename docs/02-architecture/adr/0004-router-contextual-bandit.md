# ADR-0004: Contextual bandit router, static rules first

- **Status:** Accepted · **Date:** 2026-12-05

## Context
Routing is one decision per request with an (eventually) observed reward. We need to trade cost against quality per tenant and measure regret.

## Decision
Phase 2 ships a static rules policy (task → arm table produced from BM-2 Pareto results). Phase 3 ships a contextual bandit (LinUCB as default; Thompson sampling as alternative) over features in the router spec, with propensity logging, exploration caps, and offline policy evaluation (IPS/SNIPS/DR) as a promotion gate. Hard rules always run before the learned policy. Cascade escalations are priced into the reward.

## Alternatives
Trained classifier on judge labels (good fallback if feedback is sparse); LLM-as-router (latency and cost too high); full RL (no sequential credit assignment needed).

## Consequences
+ Learns per-tenant trade-offs; measurable.
− Needs reward signal volume; delayed/sparse rewards. Mitigation: judge labels on sampled traffic, implicit signals.

## Revisit when
Reward signal < 1% of traffic for a task family for 4 weeks → switch that family to a classifier policy.
