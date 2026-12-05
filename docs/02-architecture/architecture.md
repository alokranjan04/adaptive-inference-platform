# Architecture Specification

| Field | Value |
|-------|-------|
| Status | Draft v0.1 |
| Owner | Platform Eng Lead (interim: Alok Ranjan) |
| Related | [PRD](../01-product/PRD.md), [ADRs](adr/README.md), [Data model](../03-data/data-model.md), [API](../04-api/api-spec.md) |
| Last updated | 2026-12-05 |

Diagrams use Mermaid (renders in GitHub and VS Code). The C4 levels follow Simon Brown's model: context, container, component, deployment.

**Interactive C4 diagrams** (Archify, standalone HTML with pan/zoom, dark/light themes and SVG/PNG export; open in a browser): [C1 context](c4/c1-context.html) · [C2 containers](c4/c2-containers.html) · [C3 gateway components](c4/c3-gateway-components.html) · [C4 code](c4/c4-code.html). Their JSON sources are in [c4/src/](c4/src/); see [c4/README.md](c4/README.md) to regenerate. When this document and a diagram disagree, this document wins; update the JSON source in the same PR.

---

## 1. Architectural drivers

| Driver | Source | Consequence |
|--------|--------|-------------|
| Lowest cost per resolved request at a quality floor | G-1, G-2 | Router + cache in front of every model call; per-request cost accounting |
| p95 TTFT ≤ 800 ms interactive | NFR-PERF-001 | Router in-process (no extra network hop), prefix-aware endpoint picking, warm spares |
| Drop-in OpenAI compatibility | G-5 | Gateway speaks OpenAI wire format; vLLM's OpenAI server as upstream |
| Bad model ≤ 5% traffic | G-4 | Release controller owns traffic weights; automated rollback |
| No PII in logs/training | NFR-PRIV-001, C-2 | Redaction at the gateway before any persistence; opt-in enforced in dataset builder |
| Small team | R-10 | Managed Azure services for state (PostgreSQL, Redis, Event Hubs, ADLS); one language for services |
| Local-first development | NFR-PORT-001 | Every dependency has a local substitute (see §8) |

## 2. Quality-attribute priorities

1. **Correctness and safety** (tenant isolation, PII, quality floor) — never traded.
2. **Latency** on the interactive tier.
3. **Cost.**
4. **Throughput.**
5. **Operability.**

When two conflict, the higher one wins; record the trade-off in an ADR.

## 3. System context (C4 level 1)

Interactive version: [c4/c1-context.html](c4/c1-context.html).

```mermaid
flowchart LR
  dev[App developer / service<br/>OpenAI SDK]
  admin[Tenant admin]
  sre[SRE / ML engineer]
  sopi((sopi platform))
  aoai[Azure OpenAI and<br/>other frontier APIs]
  entra[Microsoft Entra ID]
  hf[Model sources<br/>Hugging Face mirror]
  safety[Azure AI Content Safety]
  dev -- /v1/* HTTPS --> sopi
  admin -- /admin/v1/* --> sopi
  sre -- Grafana, MLflow, CLI --> sopi
  sopi -- chat completions --> aoai
  sopi -- token validation --> entra
  sopi -- approved weights intake --> hf
  sopi -- prompt shields, content filter --> safety
```

## 4. Containers (C4 level 2)

Interactive version: [c4/c2-containers.html](c4/c2-containers.html).

```mermaid
flowchart TB
  subgraph edge[Edge]
    afd[Azure Front Door + WAF]
  end
  subgraph aks[AKS cluster per region]
    gw[Gateway<br/>FastAPI, stateless<br/>auth, guardrails, cache, router, dispatch]
    emb[Embedder<br/>small encoder]
    epp[Endpoint picker<br/>Gateway API Inference Extension]
    slm[vLLM SLM pool<br/>~8B + multi-LoRA]
    mid[vLLM mid pool<br/>~70B TP=4/8]
    eml[vLLM embeddings pool]
    adm[Admin API]
    bat[Batch API + scheduler<br/>Kueue]
    bw[Batch workers<br/>vLLM offline, spot]
    rc[Release controller]
    jw[Judge worker]
    keda[KEDA]
  end
  subgraph state[Managed state]
    pg[(PostgreSQL Flexible<br/>control plane)]
    redis[(Azure Cache for Redis<br/>Enterprise: cache, limits, vectors)]
    eh[[Event Hubs<br/>Kafka API]]
    adls[(ADLS Gen2 + Delta<br/>lakehouse)]
    blob[(Blob: weights, adapters,<br/>batch files, golden sets)]
    mlf[(MLflow registry)]
    kv[(Key Vault)]
  end
  subgraph ml[Training]
    aml[Azure ML / Kubeflow<br/>SFT, DPO, GRPO]
    evr[Eval runner<br/>CI + scheduled]
  end
  ext[Frontier APIs]
  prom[(Managed Prometheus + Grafana,<br/>App Insights / Tempo)]

  afd --> gw
  gw --> emb
  gw --> redis
  gw --> epp --> slm & mid
  gw --> ext
  gw --> eml
  gw -- events --> eh --> adls
  gw -- config read --> pg
  adm --> pg
  bat --> blob
  bat --> bw --> slm
  jw --> adls
  jw --> ext
  aml --> adls
  aml --> mlf
  evr --> mlf
  rc --> pg
  rc --> mlf
  keda --> slm & mid
  slm & mid -- load weights --> blob
  gw & slm & mid -. metrics/traces .-> prom
```

### 4.1 Container responsibilities

| Container | Responsibility | Tech | Scales on | State |
|-----------|----------------|------|-----------|-------|
| Gateway | AuthN/Z, tenant resolution, limits, guardrails, cache lookups, routing, dispatch, cascade, streaming, metering, event emission | Python 3.12, FastAPI, uvicorn, httpx | RPS, concurrent streams (HPA) | Stateless; config cached from PostgreSQL with 30 s refresh + pub/sub invalidation |
| Router (library) | Hard rules, policy evaluation, propensity logging | Python package inside gateway (ADR-0005) | With gateway | Policy artefact loaded from registry |
| Embedder | Prompt embeddings for router features + semantic cache | ONNX Runtime, bge-small-class encoder | RPS | Stateless |
| Endpoint picker | Choose vLLM replica by prefix affinity, queue, KV use | Gateway API Inference Extension EPP | Replica count | Reads vLLM metrics |
| vLLM pools | Generate tokens | vLLM (pinned, ADR-0001) | KEDA on queue/KV | GPU memory only |
| Admin API | Tenants, keys, policies, budgets, price book, audit queries | FastAPI | Low | PostgreSQL |
| Batch API + scheduler | Files, batches, sharding, Kueue workloads | FastAPI + Kueue | Jobs | PostgreSQL + Blob |
| Batch workers | Offline inference per shard with checkpoints | vLLM `LLM` offline engine | Kueue | Blob checkpoints |
| Release controller | Shadow/canary progression, rollback, freezes | Python service, reconciler loop | Singleton (leader election) | PostgreSQL |
| Judge worker | Sample traffic, score with cross-family judge, write labels | Python worker | Event lag | Lakehouse |
| Eval runner | Golden-set evals for candidates; gate decisions | Python CLI in CI + scheduled job | Jobs | MLflow + Blob |
| Training | SFT/DPO/GRPO | Azure ML jobs (TRL, PEFT) | Jobs | ADLS, MLflow |

### 4.2 Gateway components (C4 level 3)

Interactive version: [c4/c3-gateway-components.html](c4/c3-gateway-components.html).

The gateway is the only container with enough internal structure to need a component view. Its components are the 16 ordered pipeline stages from the [gateway spec §2](../05-components/gateway.md#2-internal-pipeline), grouped where stages share a package or dependency:

| Component | Stages | Package | External dependency |
|-----------|--------|---------|---------------------|
| Ingress + Auth | 1–3 `Ingress`, `Authenticate`, `ResolveTask` | `services/gateway` | PostgreSQL (via config cache), Entra JWKS |
| Budget + RateLimit | 4–5 | `services/gateway` | Redis `budget:*`, `rl:*`, `cc:*` |
| InboundGuard | 6 | `sopi-guardrails` | Content Safety (local fallback), Presidio in-process |
| Exact + semantic cache | 7–9 `ExactCache`, `Embed`, `SemanticCache` | `sopi-cache` | Redis `xc:*`, `idx:sc`; Embedder |
| Route | 10 | `sopi-router` (in-process, ADR-0005) | Policy artefacts from the registry (hot-swapped) |
| Admit | 11 | `services/gateway` | Free KV tokens from the endpoint picker |
| Dispatch + Cascade | 12, 14 | `services/gateway` (`ArmClient`s) | Endpoint picker → vLLM; frontier APIs |
| OutboundGuard | 13 | `sopi-guardrails` | Content Safety |
| Respond | 15 | `services/gateway` | – |
| Finalize | 16 (shielded, after response) | `services/gateway`, `sopi-cost` | Event Hubs, Redis (cache writes, limiter reconcile) |

### 4.3 Code (C4 level 4)

Interactive version: [c4/c4-code.html](c4/c4-code.html).

No code exists yet, so this level shows the **proposed** type structure for the hot path, taken from the interfaces in the [gateway spec §2–3](../05-components/gateway.md#3-interfaces) and [router spec §2, §6](../05-components/router.md#2-interface): `Stage` / `RequestContext`, the `Router` protocol with `RoutingContext` and `RoutingDecision`, the `ArmClient` protocol and its implementations, and the static and LinUCB policies. `PolicyRouter` and `Policy` are proposed names not yet fixed by the spec. Regenerate this diagram from the code once `services/gateway` and `packages/sopi-router` exist.

## 5. Request path (online)

```mermaid
sequenceDiagram
  autonumber
  participant C as Client
  participant G as Gateway
  participant R as Redis
  participant E as Embedder
  participant RT as Router (in-proc)
  participant P as Endpoint picker
  participant V as vLLM replica
  participant F as Frontier API
  participant H as Event Hubs
  C->>G: POST /v1/chat/completions (model=auto)
  G->>G: AuthN, resolve tenant, task, limits, budget
  G->>G: Inbound guardrails (PII, injection)
  G->>R: Exact cache GET
  alt exact hit
    R-->>G: cached response
    G-->>C: 200 (X-Sopi-Cache: hit-exact)
  else miss
    G->>E: embed(prompt)
    G->>R: Semantic KNN (tenant, task namespace)
    alt semantic hit (sim ≥ threshold, verifier ok)
      G-->>C: 200 (X-Sopi-Cache: hit-semantic)
    else miss
      G->>RT: decide(context, eligible arms)
      RT-->>G: arm, propensity, policy_version
      alt self-hosted arm
        G->>P: pick replica (prefix, queue, KV)
        P-->>G: replica
        G->>V: stream generate (lora=adapter)
        V-->>G: tokens (SSE)
      else frontier arm
        G->>F: stream generate
        F-->>G: tokens
      end
      G->>G: Outbound guardrails, schema check
      opt failure / low confidence
        G->>RT: next arm (cascade)
      end
      G-->>C: SSE stream + final usage chunk
      G->>R: write caches (if eligible)
    end
  end
  G--)H: RequestEvent, RoutingDecision, UsageEvent (redacted, async)
```

### 5.1 Latency budget (interactive tier, cache miss, p95)

| Step | Budget |
|------|--------|
| TLS + Front Door | 15 ms |
| Auth, tenant, limits (Redis) | 5 ms |
| Inbound guardrails (PII + injection, parallel) | 30 ms (Content Safety API call is the long pole; local model fallback ≤ 15 ms) |
| Exact cache | 2 ms |
| Embedding | 10 ms |
| Semantic KNN | 5 ms |
| Router decision | 5 ms |
| Endpoint pick | 3 ms |
| **Platform overhead total** | **≤ 75 ms** (NFR-PERF-004 targets ≤ 40 ms excluding guardrail API calls) |
| Model TTFT (prefill + queue) | ≤ 700 ms |

Guardrail checks and embedding run concurrently where the data dependency allows (PII redaction must finish before the embedding is computed for the cache).

## 6. Learning path (offline)

```mermaid
flowchart LR
  ev[Events: request, decision,<br/>usage, feedback] --> br[(bronze)]
  br --> sv[(silver: joined,<br/>redacted, deduped)]
  sv --> js[Judge sampler] --> jl[(silver.judge_labels)]
  sv & jl --> gd[(gold: sft_examples,<br/>preference_pairs,<br/>router_ope_dataset)]
  gd --> pii{PII scan +<br/>opt-in check}
  pii -- pass --> tr[SFT / DPO / GRPO]
  pii -- fail --> stop[Snapshot rejected]
  tr --> reg[MLflow: candidate]
  reg --> ev2[Eval runner: EG-1..EG-6]
  ev2 -- pass --> sh[Shadow] --> cn[Canary 1% → 5%] --> bd[Bandit allocation]
  ev2 -- fail --> rej[Rejected + report]
  cn -- SLO burn / quality drop --> rb[Auto-rollback]
```

## 7. Deployment view (Azure — future target)

> The current build deploys only to the laptop ([ADR-0016](adr/0016-local-only-deployment-target.md)); see the [local deployment profile](../11-delivery/local-deployment-profile.md) for what runs where. This section is the production target. Its IaC is written and validated in CI, not applied.

```mermaid
flowchart TB
  afd[Front Door Premium + WAF<br/>latency routing, health probes]
  subgraph r1[Region A e.g. East US 2]
    subgraph aks1[AKS private cluster]
      np0[system pool]
      np1[cpu pool: gateway, embedder, admin, workers]
      np2[gpu-slm pool: A100/L40S]
      np3[gpu-mid pool: ND H100 v5]
      np4[gpu-spot pool: batch + training]
    end
    pg1[(PostgreSQL primary)]
    rd1[(Redis Enterprise)]
    eh1[[Event Hubs]]
    st1[(ADLS + Blob, GZRS)]
  end
  subgraph r2[Region B e.g. West US 3]
    aks2[AKS private cluster<br/>same pools]
    pg2[(PostgreSQL read replica<br/>promotable)]
    rd2[(Redis Enterprise)]
    eh2[[Event Hubs]]
    st2[(Blob replica)]
  end
  afd --> aks1 & aks2
  pg1 -. async replication .-> pg2
  st1 -. geo-replication .-> st2
```

| Concern | Decision |
|---------|----------|
| Cluster | AKS private cluster, Azure CNI Overlay, Cilium network policy, workload identity, Azure Policy add-on |
| Node pools | `system` (3× D4s), `cpu` (D8s autoscale), `gpu-slm`, `gpu-mid`, `gpu-spot` (taints per pool; GPU Operator for drivers, DCGM exporter, MIG where used) |
| Ingress | Front Door → AKS internal load balancer via Private Link; Gateway API (Envoy-based) inside the cluster |
| State per region | Redis and Event Hubs regional by design; PostgreSQL single primary with cross-region replica (control-plane writes are rare); Blob geo-replicated |
| Secrets | Key Vault + CSI driver; workload identity, no static credentials |
| GitOps | Flux (AKS extension) reconciles Helm releases from the `deploy/` folder |
| IaC | Terraform for Azure resources (ADR-0010) |
| Namespaces | `sopi-gateway`, `sopi-serving`, `sopi-batch`, `sopi-learning`, `sopi-observability`, `sopi-system` |

## 8. Environments

| Env | Purpose | Infra | Models | Data |
|-----|---------|-------|--------|------|
| `local` (**only deployed env**, ADR-0016) | Development, integration, benchmarks | Laptop: docker compose (Postgres, Redis 8, Redpanda, SeaweedFS (S3), MLflow, OTel, Prometheus, Grafana, Jaeger) + kind (KEDA, Kueue, EPP) + vLLM on RTX 4060 + Ollama on CPU | Qwen2.5-1.5B + LoRA (slm), Qwen2.5-7B Q4 (mid), MockArm (frontier) | Synthetic |
| `ci` | Automated tests | kind cluster + testcontainers | Tiny model + mocks | Synthetic + golden fixtures |
| `dev` | Integration on Azure — *specified, not deployed* | 1 region, small AKS, 1 GPU node (spot) | 8B SLM | Synthetic + opted-in samples |
| `staging` | Pre-prod, load and chaos — *specified, not deployed* | 1 region, production-shaped | 8B + 70B | Replayed redacted traces |
| `prod` | Production — *specified, not deployed* | 2 regions active-active | Full fleet | Live |

Every component reads its dependencies from configuration; switching from local substitutes to Azure services is configuration only (no code branches by environment).

## 9. Cross-cutting concerns

| Concern | Approach | Spec |
|---------|----------|------|
| Configuration | Pydantic settings from env + config maps; tenant/policy config from PostgreSQL with versioning | [Data model](../03-data/data-model.md) |
| Identity | Entra ID (OIDC) for humans and services; API keys for tenant apps (hashed, prefixed `sk-sopi-`) | [Security](../09-security/security-privacy.md) |
| Observability | OpenTelemetry SDK, GenAI semantic conventions, Prometheus metrics, structured JSON logs | [Observability](../08-operations/observability.md) |
| Resilience | Timeouts, retries with budget, circuit breakers per arm, bulkheads per tier | [Reliability](../08-operations/reliability-dr.md) |
| Idempotency | `Idempotency-Key` header on mutating admin and batch endpoints | [API](../04-api/api-spec.md) |
| Versioning | API `/v1` stable; event schemas versioned (`schema_version`); policies and models versioned in registry | [Events](../03-data/event-schemas.md) |
| Feature flags | Per tenant/task flags in PostgreSQL (`feature_flags` table) read through the config cache | |

## 10. Key architectural decisions

See the [ADR index](adr/README.md). The most consequential: vLLM as engine (ADR-0001), AKS rather than managed endpoints (ADR-0002), contextual bandit router in-process (ADR-0004, ADR-0005), 8B + LoRA / 70B / frontier topology (ADR-0003), PostgreSQL control plane (ADR-0008), Python service stack (ADR-0009).
