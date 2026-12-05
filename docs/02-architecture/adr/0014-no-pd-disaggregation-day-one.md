# ADR-0014: No prefill/decode disaggregation on day one

- **Status:** Accepted · **Date:** 2026-12-05

## Decision
Serve prefill and decode on the same replicas with chunked prefill. Disaggregated serving (llm-d style) is a phase-4 research item.

## Revisit when
Long-prompt RAG traffic dominates and p95 TTFT misses SLO-3 after chunked prefill and prefix caching are tuned.
