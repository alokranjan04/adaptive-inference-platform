# ADR-0005: Router runs in-process in the gateway

- **Status:** Accepted · **Date:** 2026-12-05

## Context
FR-RTR-009 caps router overhead at 10 ms p95. A network hop to a router service adds latency and a failure point.

## Decision
The router is a Python package (`sopi-router`) imported by the gateway. Policies are versioned artefacts (JSON/NPZ for linear models, ONNX for neural reward models) loaded from the registry and hot-swapped atomically. Online parameter updates for the bandit are computed by an offline/nearline updater (every 15 min) and published as new policy versions; the gateway never mutates policy state on the request path.

## Consequences
+ No extra hop; simple failure model (router failure → static fallback policy in the same process).
− Policy rollout is coupled to gateway config refresh (≤ 60 s). Acceptable.

## Revisit when
Router needs a model too large for gateway pods (> 200 MB or GPU).
