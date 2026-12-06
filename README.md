# sopi: Self-Optimizing LLM Inference Platform

An OpenAI-compatible inference platform on Azure AKS + vLLM that routes each request to the cheapest model that meets a quality floor, and improves its small models from its own traffic.

This repository is built **spec-first**. Start with [docs/README.md](docs/README.md): PRD, architecture, ADRs, data model, API contract, component specs, test and eval specs, observability, security and governance.

- Traceability: `python tools/traceability.py --check` (every requirement has a test or eval gate)
- Deployment: local laptop only, zero cloud cost (ADR-0016); Azure is the documented future target.
- Production readiness: local phase gates do not authorize deployment; see [the readiness plan](docs/11-delivery/production-readiness.md).
- Status: specification draft v0.3; implementation starts after the build plan is approved ([docs/11-delivery/build-plan.md](docs/11-delivery/build-plan.md)).

All cost and savings figures are MODELLED until a benchmark (BM-n) replaces them.
