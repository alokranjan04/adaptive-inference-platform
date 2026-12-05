# Responsible AI

| Field | Value |
|-------|-------|
| Status | Draft v0.1 |
| Owner | Risk.Approver role (interim: Alok Ranjan) |
| Frameworks | NIST AI RMF 1.0 (Govern, Map, Measure, Manage), ISO/IEC 42001, Microsoft Responsible AI Standard principles |
| Last updated | 2026-12-05 |

## 1. Scope and role

The platform is general-purpose inference infrastructure. Tenants decide their use cases. The platform is responsible for: the models it serves and trains, its routing decisions (which affect answer quality), its caching (which can return a different user's answer within the same tenant), its guardrails, and transparency about all of these.

## 2. Harms analysis

| Harm | Source in this platform | Mitigation | Measure |
|------|-------------------------|------------|---------|
| Lower-quality answers for some users or languages because the router sends them to a cheaper model | Router | Quality floor per task, slice metrics by language/difficulty in golden sets, `auto-quality` option | Eval slices; online judge by language |
| Wrong answer from semantic cache | Cache | Thresholds, verifier, off for personalised tasks | False-hit ratio |
| Harmful or unsafe content | Models | Content safety, safety suites, canary | EG-4, guardrail metrics |
| Privacy loss | Logging, training | Redaction, opt-in, retention, DSAR | DQ scans, pii_leak suite |
| Bias amplified by training on production traffic | Learning loop | Per-tenant caps, stratified sampling, bias slices in golden sets, human review | Slice gaps |
| Over-reliance / lack of transparency | All | Routing transparency headers, model cards, published eval summaries | Documentation completeness |
| Environmental cost | Serving/training | Cheapest-adequate-model routing reduces compute; report GPU-hours per round | GPU-hours, tokens/kWh estimate |

## 3. Transparency

- Every response carries `X-Sopi-Arm` and `X-Sopi-Model-Version`.
- Model cards for every served artefact, accessible to tenant admins.
- Tenants can see their routing mix and quality per task in dashboards.
- Published (internal) eval summaries per release.

## 4. Human oversight

- Humans approve high-risk releases (release controller §5).
- Humans calibrate judges monthly and review a stratified sample of labels.
- Kill switches: learned router off, semantic cache off per task, arm exclusion pins, release rollback — all operable by on-call without code changes.

## 5. Fairness and quality slices

Golden sets are tagged by language, domain, difficulty and (where tenants provide it and consent) user segment. EG-1 is evaluated per slice with ≥ 50 items; a slice regression beyond margin blocks promotion even if the aggregate passes.

## 6. Regulatory notes (to be validated by Legal)

- EU AI Act: the platform as infrastructure is unlikely to be a high-risk system itself; general-purpose AI model provider obligations may apply if fine-tuned models are distributed outside the organisation. Tenants deploying high-risk use cases must receive the documentation (model cards, eval reports, logs) they need as deployers.
- India DPDP Act 2023 and GDPR: processor obligations in the security doc §7.
- Sector rules (finance, health) handled via `regulated` tenant flag: no exploration, strict streaming safety, mask_all PII, pinned arms if required.
