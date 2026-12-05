# Security and Privacy Specification

| Field | Value |
|-------|-------|
| Status | Draft v0.1 |
| Owner | Security Lead (interim: Alok Ranjan) |
| Requirements | NFR-SEC-001..003, NFR-PRIV-001/002, NFR-AUD-001, FR-ADM-001..003, C-1..C-3 |
| Frameworks | OWASP Top 10 for LLM Applications (2025), OWASP ASVS L2, STRIDE, Microsoft Cloud Security Benchmark, CIS AKS benchmark |
| Last updated | 2026-12-05 |

## 1. Security objectives

1. Tenant isolation: no tenant can read, infer or affect another tenant's data, cache entries, adapters or spend.
2. Confidentiality of prompts/responses: minimum retention, redaction before persistence, encryption everywhere.
3. Integrity of models and policies: only approved, verified artefacts serve traffic.
4. Accountability: every privileged action and every model version that processed data is auditable.
5. Abuse resistance: no unbounded consumption, injection-resistant tool use.

## 2. Trust boundaries

```mermaid
flowchart LR
  subgraph Internet
    C[Clients]
  end
  subgraph Edge[Trust boundary 1: Edge]
    FD[Front Door + WAF]
  end
  subgraph Cluster[Trust boundary 2: AKS private network]
    GW[Gateway] --> SRV[vLLM pools]
    GW --> ADM[Admin API]
  end
  subgraph PaaS[Trust boundary 3: Private endpoints]
    PG[(PostgreSQL)] 
    RD[(Redis)]
    EH[[Event Hubs]]
    ST[(Storage)]
    KV[(Key Vault)]
  end
  subgraph External[Trust boundary 4: Third parties]
    FR[Frontier APIs]
    CS[Content Safety]
  end
  C --> FD --> GW
  GW --> PG & RD & EH
  SRV --> ST
  GW --> FR & CS
```

## 3. Threat model (STRIDE)

| ID | Threat | STRIDE | Asset | Mitigations | Tests |
|----|--------|--------|-------|-------------|-------|
| TM-01 | Stolen API key used by attacker | S | Tenant spend, data | Key scopes, expiry, IP allow-lists (optional), anomaly alerts (ALR-SEC-01), fast revocation (≤ 5 s), hashed storage | TC-SEC-001/006 |
| TM-02 | Cross-tenant cache hit | I | Responses | Tenant in every cache key and index filter; fuzz tests | TC-CCH-007 |
| TM-03 | Cross-tenant admin access | E | Config | Entra RBAC, tenant-scoped roles, PostgreSQL RLS | TC-TEN-003, TC-SEC-013 |
| TM-04 | PII persisted in logs/events | I | Personal data | Redact before persistence, log field denylist, DQ scans, canary tests | TC-GRD-001, TC-OBS-006 |
| TM-05 | Prompt injection (direct/indirect) causes data exfiltration or unwanted tool calls | T/E | Downstream systems | Prompt Shields, tool-output scanning, platform minimum block for agent workloads, no platform-side tool execution | TC-GRD-006/007 |
| TM-06 | Jailbreak produces harmful content | – (Safety) | Reputation | Outbound content safety, EG-4 | TC-GRD-008 |
| TM-07 | Malicious / tampered model weights (pickle RCE, backdoor) | T/E | Cluster | safetensors only, SHA-256 verification, registry approval, licence/provenance intake, scan with model scanners | TC-SRV-004, TC-SEC-012 |
| TM-08 | Training-data poisoning via feedback or opt-in traffic | T | Model quality | Per-tenant caps (≤ 30% of a dataset), outlier/anomaly filters, human review sample, eval gates, canary | TC-LRN-*, EG-1..4 |
| TM-09 | Model memorises and leaks training data | I | Personal data | PII scan of snapshots, canary strings, `safety/pii_leak` suite | EG-4 |
| TM-10 | Denial of wallet / unbounded consumption | D | Spend, capacity | Rate limits, TPM, max_tokens caps, budgets, admission control, WAF rate rules | TC-SEC-010 |
| TM-11 | Audit log tampering | R | Accountability | Append-only trigger, hash chain, WORM anchors | TC-ADM-002/003 |
| TM-12 | Secret leakage from repo/pods | I | Credentials | Workload identity, Key Vault CSI, gitleaks, no env secrets | TC-SEC-005 |
| TM-13 | Supply-chain compromise of images/dependencies | T | Cluster | Pinned digests, SBOM (syft), signing (cosign/Notation), admission policy (Ratify/Azure Policy) to allow signed images only, Dependabot | TC-SEC-011 |
| TM-14 | Frontier provider data retention | I | Prompts | Contracts/DPAs with zero-retention or abuse-monitoring opt-out where available; mask_external default | Governance review |
| TM-15 | Router manipulation (forcing expensive arm) | T | Spend | Concrete arm selection limited by tenant arm allow-list; budget caps | TC-GW-007/030 |
| TM-16 | System prompt / template leakage | I | IP | Templates hold no secrets; `safety/prompt_leak` suite | TC-SEC-009 |
| TM-17 | Embedding inversion from semantic cache | I | Prompts | Vectors stored only in tenant-scoped, private Redis; no vector export API; TTLs | Architecture review |
| TM-18 | Insider misuse of raw payload store | I/R | Prompts | `Data.RawReader` role with JIT (PIM) approval, justification, audit, 30-day max retention | Access review |

### 3.1 OWASP Top 10 for LLM Applications (2025) mapping

| OWASP | Risk | Controls in this platform |
|-------|------|---------------------------|
| LLM01 | Prompt Injection | Prompt Shields on user + tool/document content; platform minimums; indirect-injection eval suite |
| LLM02 | Sensitive Information Disclosure | PII redaction, mask_external, retention limits, snapshot scans, pii_leak suite |
| LLM03 | Supply Chain | Model intake checklist, safetensors, hashes, signed images, SBOM, licence review |
| LLM04 | Data and Model Poisoning | Opt-in only data, per-tenant caps, filters, human review, eval gates, canary |
| LLM05 | Improper Output Handling | JSON-schema validation, guided decoding, content safety, documentation that clients must treat output as untrusted |
| LLM06 | Excessive Agency | Platform executes no tools; tool calls returned to client; agent workload stricter injection policy |
| LLM07 | System Prompt Leakage | No secrets in prompts; prompt_leak suite |
| LLM08 | Vector and Embedding Weaknesses | Tenant-scoped vector index, no cross-tenant retrieval, no export |
| LLM09 | Misinformation | Groundedness checks for RAG, quality floors, judge monitoring |
| LLM10 | Unbounded Consumption | Rate/TPM limits, budgets, max_tokens caps, admission control |

## 4. Identity and access

### 4.1 Authentication

- Humans: Entra ID with MFA and Conditional Access; privileged roles via PIM (just-in-time, time-bound, approval for `Platform.Admin`, `Data.RawReader`).
- Services: AKS workload identity federated to managed identities; PostgreSQL Entra authentication; no passwords.
- Tenant apps: API keys (hashed with HMAC-SHA256 + pepper from Key Vault) or Entra tokens.

### 4.2 Authorisation matrix

| Capability | Platform.Admin | Platform.Operator | Tenant.Admin | Tenant.Viewer | ML.Engineer | Risk.Approver | FinOps.Viewer |
|------------|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| Create/delete tenants | ✓ | | | | | | |
| Manage own tenant keys/tasks/guardrails | ✓ | | ✓ | | | | |
| View own tenant usage | ✓ | ✓ | ✓ | ✓ | | | ✓ |
| Pins (global) | ✓ | ✓ | | | | | |
| Pins (own tenant) | ✓ | ✓ | ✓ | | | | |
| Register artefacts / start releases | | | | | ✓ | | |
| Approve high-risk releases | | | | | | ✓ | |
| Rollback / freeze | ✓ | ✓ | | | ✓ (own releases) | ✓ | |
| Price book | ✓ | | | | | | ✓ (read) |
| Audit queries | ✓ | | own tenant | | | ✓ | |

Raw payload read is not granted to any role above; it needs the separate `Data.RawReader` role, activated just-in-time through PIM with approval and justification.

Separation of duties: the person who registers a high-risk artefact cannot approve its release.

## 5. Network security

- AKS private cluster; API server private; Azure CNI Overlay; Cilium network policies default-deny per namespace with explicit allows.
- All PaaS via Private Endpoints; public network access disabled (Azure Policy enforced).
- Egress through Azure Firewall with FQDN allow-list (frontier providers, Content Safety, package mirrors in non-prod only).
- Front Door Premium with WAF (OWASP managed rules + bot protection + rate rules per IP).

## 6. Data protection

| Control | Implementation |
|---------|----------------|
| In transit | TLS 1.2+ everywhere; mTLS inside cluster via service mesh optional (phase 4) |
| At rest | CMK in Key Vault (HSM-backed for prod) for Storage, PostgreSQL, Event Hubs, Redis Enterprise, managed disks |
| Field-level | Raw payload store encrypted with per-tenant data keys (envelope encryption) so tenant deletion = key destruction (crypto-shredding) |
| Retention | Per data model §7; enforced by lifecycle jobs (TC-DAT-005) |
| Residency | `data_region` per tenant; storage and processing in-region; frontier deployments chosen per region |
| Minimisation | Embeddings and redacted text only where needed; raw only for opted-in tenants |

## 7. Privacy (GDPR / DPDP-style obligations as processor)

- Roles: tenant is controller; platform operator is processor; frontier providers are sub-processors (listed, with DPAs).
- Lawful basis for training: explicit tenant opt-in (contractual), per-tenant, revocable for future rounds.
- Data subject rights: deletion via FR-ADM-003 (≤ 30 days); access/export via audit + lakehouse query by subject key.
- DPIA required before onboarding a tenant whose tasks process special-category data.
- Records of processing maintained in governance register.

## 8. Secure SDLC

| Stage | Control |
|-------|---------|
| Design | Threat model update for each new component (this doc), security review in ADRs |
| Code | Branch protection, 1+ reviewer (2 for security-sensitive paths via CODEOWNERS), signed commits |
| Build | SAST (CodeQL/semgrep), SCA (Dependabot/OSV), secrets (gitleaks), IaC scan (checkov/tfsec), container scan (Trivy), SBOM (syft), image signing |
| Deploy | Admission policy: signed images from approved registry only; Pod Security Standards `restricted`; no privileged pods except GPU Operator components |
| Run | Defender for Containers, Defender for Cloud posture, audit logs to SIEM (Sentinel), vulnerability SLAs: Critical 7 days, High 30 days |
| Test | DAST (ZAP), LLM red-team (garak, PyRIT), annual external pen test |

## 9. Model intake checklist (base models and external providers)

1. Licence permits commercial use and fine-tuning; obligations recorded.
2. Provenance: source repository, revision hash, publisher identity.
3. Format: safetensors only; config and tokenizer reviewed.
4. Scan: model file scanner for embedded code; hash recorded.
5. Safety baseline: EG-4 suites run on the base model.
6. Model card created from template; risk tier assigned.
7. Approval: ML Lead + Risk.Approver (+ Legal for licence exceptions).

## 10. Local build security profile (ADR-0016)

- All service ports bind to `127.0.0.1` (compose) or are reached via `kubectl port-forward` (kind); nothing is exposed on the LAN.
- Secrets: a git-ignored `.env.local`, generated by `make secrets` with random values; the API-key pepper and any real provider key live only there. `gitleaks` runs in pre-commit.
- No real customer data: synthetic data and public datasets only, so raw-payload storage is enabled only for synthetic test tenants.
- Model weights are downloaded only from pinned Hugging Face revisions or the Ollama library, with hashes recorded (TM-07 still applies).
- Network, Front Door/WAF, Private Endpoints, CMK and PIM controls (§4.1, §5, §6) are production-target controls, validated in IaC policy checks, not exercised locally.

