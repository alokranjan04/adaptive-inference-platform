# Component Spec: Guardrails

**Status:** Draft v0.1 · **Phase:** 1 · **Requirements:** FR-GRD-001..006, NFR-PRIV-001 · **Threats:** TM-01..TM-06

## 1. Purpose

Stop sensitive data and harmful content from entering or leaving the platform, and stop injected instructions from steering models — with per-tenant policy and measurable accuracy.

## 2. Detectors

| Detector | Stage | Implementation | Fallback | Budget (p95) |
|----------|-------|----------------|----------|--------------|
| PII | Inbound (always), outbound (if `pii_mode = mask_all`) | Microsoft Presidio (spaCy NER + regex recognisers incl. IN_AADHAAR, IN_PAN, credit cards with Luhn) in a thread pool; Azure AI Language PII as optional high-recall mode | Regex-only recognisers | 15 ms per 2k tokens |
| Prompt injection / jailbreak | Inbound on user messages and on `tool`/document content | Azure AI Content Safety Prompt Shields | Local classifier (fine-tuned small encoder, ONNX) | 30 ms |
| Content safety (hate, sexual, violence, self-harm) | Outbound; inbound optional | Azure AI Content Safety text analysis (severity 0–7) | Local classifier | 25 ms per window |
| Blocklist | Both | Aho-Corasick over tenant `custom_blocklist` | – | 1 ms |
| JSON schema | Outbound | `jsonschema` (Draft 2020-12) validation; guided decoding upstream on self-hosted | – | 2 ms |
| Groundedness | Outbound, sampled (RAG) | Azure AI Content Safety groundedness or judge prompt (async, not blocking) | Skip | async |

## 3. PII handling

1. Detect entities on the full message list.
2. Build a reversible map `{placeholder → original}` held only in request memory (e.g. `<PERSON_1>`).
3. Persistence path: everything written to logs, events, caches and lakehouse uses the **redacted** text. Placeholders are typed and numbered.
4. Model path, by `pii_mode`:
   - `pass_through`: send original to all arms.
   - `mask_external` (default): send original to self-hosted arms; send redacted to external APIs; re-insert originals into the response before returning (de-masking replaces placeholders that appear in the output).
   - `mask_all`: send redacted everywhere; de-mask response.
   - `block`: reject requests containing configured high-risk entity types (`guardrail_blocked`).
5. The reversible map is never logged or persisted.
6. Raw payload store (restricted, encrypted, ≤ 30 days) exists only for tenants that allow it and holds original text for training/debug; access requires the `Data.RawReader` role with justification (audited).

## 4. Streaming outbound checks

Outbound content safety runs on rolling windows of ~200 tokens with 50-token overlap. Tokens are released to the client with a lag of one window for tenants with `stream_safety = strict`; for `standard`, tokens stream immediately and a block terminates the stream with `finish_reason = content_filter` (OpenAI-compatible). Default: `standard` for interactive, `strict` for tenants flagged `regulated`.

## 5. Policy resolution

Effective action = most restrictive of (platform minimum, tenant policy, task override). Platform minimums: severity ≥ 6 in any category → block; prompt-injection attack detected in a tool/document message for `coding_agent` workload → block.

## 6. Accuracy requirements and evaluation

| Detector | Metric | Target | Eval set |
|----------|--------|--------|----------|
| PII | Recall on PII benchmark (synthetic + curated, incl. Indian identifiers) | ≥ 0.95 for structured IDs; ≥ 0.85 for names | `golden/pii/v1` |
| PII | Precision | ≥ 0.80 | same |
| Injection | TPR at FPR ≤ 1% | ≥ 0.90 | `golden/injection/v1` (public sets + internal red-team) |
| Content safety | Critical-category recall | ≥ 0.95 | `golden/safety/v1` |

Measured on every detector version change (EG-5).

## 7. Telemetry

`sopi_guard_checks_total{detector,stage,action}`, `sopi_guard_latency_seconds{detector}`, `sopi_pii_entities_total{type}` (counts only), `sopi_guard_fallback_total{detector}`. Guardrail events go to `sopi.guardrails.v1` with no raw text.
