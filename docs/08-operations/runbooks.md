# Runbooks

| Field | Value |
|-------|-------|
| Status | Draft v0.1 (skeletons; each runbook is completed and drill-tested before its component goes to production) |
| Owner | SRE Lead |
| Format | Symptoms · Impact · Diagnose · Mitigate · Escalate · Verify · Follow-up |
| Last updated | 2026-12-05 |

## Incident management summary

| Severity | Definition | Response | Comms |
|----------|-----------|----------|-------|
| SEV-1 | Data leak / cross-tenant exposure / PII in persisted data / full outage / safety failure at scale | Page immediately, IC assigned, 15-min updates | Status page + affected tenants within 1 h; Security + Legal for data incidents |
| SEV-2 | SLO fast burn, single-region outage, wrong billing, bad model > 1% traffic | Page, 30-min updates | Status page |
| SEV-3 | Degraded non-critical function | Ticket, next business day | Internal |

Roles: Incident Commander, Ops lead, Comms lead, Scribe. Postmortem (blameless, [template](../10-governance/templates/postmortem.md)) for every SEV-1/2 within 5 business days; action items tracked to closure.

---

## RB-01 Upstream errors high (ALR-GW-01)
- **Diagnose:** Router dashboard → which arm? Breaker states. For self-hosted: pool readiness, XID errors, OOM kills. For frontier: provider status page, 429 vs 5xx.
- **Mitigate:** If one arm: create exclusion pin (`POST /admin/v1/routing/pins`, `excluded_arms=[arm]`, expiry 2 h). If frontier 429: lower frontier share by raising λ temporarily for non-regulated tenants or enable burst to mid. If all arms: check gateway egress/DNS/Private Link.
- **Verify:** 5xx < 0.5% for 15 min. Remove pin after root cause fixed.

## RB-02 SLO burn
- **Diagnose:** Which SLO/tier/arm/version? Recent releases (`sopi_release_weight`)? Load spike?
- **Mitigate:** Roll back recent release (`:rollback`); scale out pool (raise KEDA min); enable frontier burst; shed batch.
- **Follow-up:** Freeze auto-created if a version burned > 25%; lift only after fix.

## RB-03 Redis unavailable
- Gateway fails open for 60 s then closed for hard-budget tenants. Check Azure Cache health, failover status. If prolonged, set `limiter_fail_open_extended=true` flag (requires Platform.Operator, audited) for non-regulated tenants. Caches cold after recovery: expect frontier cost spike.

## RB-04 Config DB unreachable
- Inference continues on snapshot (≤ 24 h). Check PG HA state; trigger failover if primary unhealthy > 5 min. Admin changes blocked; communicate to tenant admins.

## RB-05 Embedder degraded
- Semantic cache skipped automatically. Scale embedder; check CPU throttling; roll back embedder version.

## RB-06 Queue time / KV saturation
- Confirm KEDA at max; check node autoscaler events (quota?). Mitigate: raise maxReplicas if quota allows; tighten admission (`kv_admit_factor` 0.8 → 0.7); route more to frontier (temporary λ change); preempt batch. Long-term: capacity plan.

## RB-07 GPU node fault (XID / not ready)
- Cordon and drain node; GPU Operator health check; replace node (delete VMSS instance). Warm spare absorbs load. Collect `nvidia-bug-report` for Azure support if recurring.

## RB-08 Router latency / exploration over cap
- Check policy version and feature extraction timings; roll back policy (`router_learned_enabled=false` kill switch → static). For exploration over cap: verify tenant caps in config; roll back policy; file S2 bug.

## RB-09 Quality drift / schema violations
- Auto-pin already excluded the arm for the family. Compare judge scores by version; check recent adapter/quantised/template releases; inspect sampled failures (restricted access). Roll back the artefact; keep pin until offline eval reproduces and fix ships.

## RB-10 Semantic cache false hits
- Auto-threshold raise applied; review sampled false hits; consider disabling semantic cache for the task (`cache_mode=exact`); invalidate task cache.

## RB-11 PII detected in persisted data — SEV-1
- **Contain:** stop the writer path (feature flag `persist_payloads=false`), quarantine affected partitions, revoke read access to affected tables.
- **Assess:** scope (tables, tenants, time range), root cause (detector miss? new entity type?).
- **Eradicate:** delete/rewrite affected rows (Delta DELETE + VACUUM with retention override approved by Security), purge caches, rebuild snapshots if affected; check whether any training snapshot or artefact consumed the data (lineage) → retire artefacts if needed.
- **Notify:** Security Lead, DPO/Legal; tenant notification per contract/regulation timelines.

## RB-12 vLLM engine upgrade (planned change)
1. Read release notes for flag/metric changes; update chart and dashboards.
2. Staging: deploy new digest; run TC-OBS-004 metric contract, BM-1 regression (±5%), eval gates for all served variants.
3. Prod: canary one replica per pool for 24 h (compare TTFT/ITL/errors).
4. Roll out pool by pool; keep previous digest for rollback.

## RB-13 Auto-rollback executed / long freeze
- Confirm rollback completed (weight 0, previous binding restored). Review evidence in `release_steps.evidence`. Decide: fix and re-release, or abandon. Freezes > 24 h: review cause, lift with reason.

## RB-14 Event pipeline lag / drops
- Check Event Hubs throughput units/partitions, consumer lag, Capture/streaming job health. Drops are data loss for training and billing reconciliation: page; reconcile billing from gateway metrics for the gap and record an incident note.

## RB-15 Spend anomaly / frontier burst high
- Identify tenant/task/arm driving cost; check for abuse (unbounded consumption), cache outage, GPU capacity loss shifting traffic to frontier. Mitigate with tenant rate limits or capacity restore; notify tenant admin.

## RB-16 Batch job at risk
- Check spot availability/evictions; promote to urgent queue (on-demand); split remaining shards; notify job owner.

## RB-17 Security signals (auth spikes, audit chain)
- Auth spike: identify key/IP; rate-limit or revoke key; check for credential stuffing. Audit chain break: SEV-1; preserve evidence; compare with anchored hashes in WORM storage; investigate DB access logs.
