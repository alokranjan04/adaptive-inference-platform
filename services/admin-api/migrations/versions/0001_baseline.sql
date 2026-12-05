-- =====================================================================
-- sopi control-plane schema (PostgreSQL 16+)
-- Status: Draft v0.1 (2026-12-05). Reference DDL; Alembic migrations in
-- services/*/migrations MUST produce a schema equivalent to this file
-- (verified by TC-DAT-001 schema-diff test).
-- Conventions:
--   * snake_case, plural table names, UUID v7 primary keys (app-generated)
--   * every mutable table has created_at, updated_at, version (optimistic lock)
--   * soft delete via deleted_at only where noted; audit_log is append-only
--   * money in NUMERIC(18,8) USD; tokens in BIGINT
-- =====================================================================

-- gen_random_uuid() is core since PostgreSQL 13; no pgcrypto needed.
CREATE EXTENSION IF NOT EXISTS citext;   -- allow-listed on Azure PostgreSQL Flexible Server (azure.extensions)

CREATE SCHEMA IF NOT EXISTS sopi;
SET search_path = sopi, public;

-- ---------------------------------------------------------------------
-- Enumerations
-- ---------------------------------------------------------------------
CREATE TYPE tenant_status      AS ENUM ('active', 'suspended', 'deleted');
CREATE TYPE pii_mode           AS ENUM ('pass_through', 'mask_external', 'mask_all', 'block');
CREATE TYPE budget_mode        AS ENUM ('hard', 'soft');
CREATE TYPE arm_kind           AS ENUM ('slm', 'mid', 'frontier', 'embedding');
CREATE TYPE arm_hosting        AS ENUM ('self_hosted', 'external_api');
CREATE TYPE workload_type      AS ENUM ('chat', 'rag', 'extraction', 'classification', 'coding_agent', 'summarisation', 'creative', 'embedding', 'general');
CREATE TYPE artefact_kind      AS ENUM ('base_model', 'adapter', 'quantised_variant', 'router_policy', 'prompt_template', 'judge', 'embedder');
CREATE TYPE lifecycle_stage    AS ENUM ('candidate', 'evaluating', 'rejected', 'shadow', 'canary', 'production', 'deprecated', 'retired');
CREATE TYPE release_status     AS ENUM ('pending', 'shadow', 'canary', 'promoted', 'rolled_back', 'aborted');
CREATE TYPE eval_status        AS ENUM ('queued', 'running', 'passed', 'failed', 'error');
CREATE TYPE batch_status       AS ENUM ('validating', 'failed', 'in_progress', 'finalizing', 'completed', 'expired', 'cancelling', 'cancelled');
CREATE TYPE principal_kind     AS ENUM ('user', 'service', 'api_key', 'system');
CREATE TYPE cache_mode         AS ENUM ('off', 'exact', 'exact_and_semantic');
CREATE TYPE guard_action       AS ENUM ('allow', 'flag', 'mask', 'block');
CREATE TYPE pricing_basis      AS ENUM ('contract', 'on_demand', 'reserved', 'spot');

-- ---------------------------------------------------------------------
-- Tenancy
-- ---------------------------------------------------------------------
CREATE TABLE tenants (
    tenant_id          UUID PRIMARY KEY,
    slug               CITEXT NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9][a-z0-9-]{1,62}$'),
    display_name       TEXT   NOT NULL,
    status             tenant_status NOT NULL DEFAULT 'active',
    data_region        TEXT   NOT NULL,                       -- e.g. 'us', 'eu', 'in'
    regulated          BOOLEAN NOT NULL DEFAULT FALSE,        -- FR-RTR-006: no exploration
    training_opt_in    BOOLEAN NOT NULL DEFAULT FALSE,        -- C-2, FR-LRN-002
    pii_mode           pii_mode NOT NULL DEFAULT 'mask_external',
    budget_mode        budget_mode NOT NULL DEFAULT 'hard',
    monthly_budget_usd NUMERIC(18,2),                          -- NULL = unlimited
    lambda_cost        REAL NOT NULL DEFAULT 0.5 CHECK (lambda_cost BETWEEN 0 AND 5),   -- reward λ
    mu_latency         REAL NOT NULL DEFAULT 0.1 CHECK (mu_latency BETWEEN 0 AND 5),    -- reward μ
    exploration_cap    REAL NOT NULL DEFAULT 0.03 CHECK (exploration_cap BETWEEN 0 AND 0.05),
    raw_retention_days INT  NOT NULL DEFAULT 30 CHECK (raw_retention_days BETWEEN 0 AND 30),
    batch_discount     REAL NOT NULL DEFAULT 0.5 CHECK (batch_discount BETWEEN 0 AND 1),
    owner_principal    TEXT NOT NULL,                          -- Entra object id of owner
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at         TIMESTAMPTZ,
    version            INT NOT NULL DEFAULT 1,
    CONSTRAINT regulated_no_explore CHECK (NOT regulated OR exploration_cap = 0)
);

CREATE TABLE api_keys (
    key_id         UUID PRIMARY KEY,
    tenant_id      UUID NOT NULL REFERENCES tenants(tenant_id),
    name           TEXT NOT NULL,
    prefix         CHAR(12) NOT NULL UNIQUE,                   -- 'sk-sopi-xxxx' shown to users
    key_hash       BYTEA NOT NULL,                             -- HMAC-SHA256(pepper, secret); secret never stored
    scopes         TEXT[] NOT NULL DEFAULT ARRAY['inference'], -- inference, batch, feedback, admin:read, admin:write
    rpm_limit      INT,                                        -- overrides tenant quota if lower
    tpm_limit      INT,
    expires_at     TIMESTAMPTZ,
    last_used_at   TIMESTAMPTZ,
    revoked_at     TIMESTAMPTZ,
    created_by     TEXT NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX api_keys_tenant_idx ON api_keys(tenant_id) WHERE revoked_at IS NULL;

CREATE TABLE tenant_quotas (
    tenant_id          UUID NOT NULL REFERENCES tenants(tenant_id),
    tier               TEXT NOT NULL CHECK (tier IN ('interactive', 'standard', 'batch')),
    requests_per_min   INT  NOT NULL CHECK (requests_per_min > 0),
    tokens_per_min     BIGINT NOT NULL CHECK (tokens_per_min > 0),
    max_concurrent     INT  NOT NULL CHECK (max_concurrent > 0),
    batch_tokens_per_day BIGINT,
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    version            INT NOT NULL DEFAULT 1,
    PRIMARY KEY (tenant_id, tier)
);

-- Task registry: a tenant's named tasks with policy (FR-GW-005, FR-GW-009, FR-CCH-004)
CREATE TABLE tasks (
    task_id               UUID PRIMARY KEY,
    tenant_id             UUID NOT NULL REFERENCES tenants(tenant_id),
    name                  TEXT NOT NULL CHECK (name ~ '^[a-z0-9_.-]{1,64}$'),
    task_family           TEXT NOT NULL,                       -- maps to golden set + adapter family
    workload              workload_type NOT NULL,
    tier                  TEXT NOT NULL DEFAULT 'standard' CHECK (tier IN ('interactive', 'standard', 'batch')),
    default_max_tokens    INT  NOT NULL DEFAULT 512,
    max_max_tokens        INT  NOT NULL DEFAULT 4096,
    cache_mode            cache_mode NOT NULL DEFAULT 'exact',
    semantic_threshold    REAL CHECK (semantic_threshold BETWEEN 0.80 AND 1.0),
    cache_ttl_seconds     INT  NOT NULL DEFAULT 86400,
    verify_semantic_hits  BOOLEAN NOT NULL DEFAULT FALSE,
    cascade_enabled       BOOLEAN NOT NULL DEFAULT TRUE,
    confidence_floor      REAL,                                -- mean token logprob threshold for cascade
    data_class            TEXT NOT NULL DEFAULT 'internal' CHECK (data_class IN ('public', 'internal', 'confidential', 'restricted')),
    quality_floor         REAL NOT NULL DEFAULT 0.48,          -- judge win-rate floor vs frontier
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    version               INT NOT NULL DEFAULT 1,
    UNIQUE (tenant_id, name),
    CHECK (default_max_tokens <= max_max_tokens),
    CHECK (cache_mode <> 'exact_and_semantic' OR semantic_threshold IS NOT NULL)
);

-- ---------------------------------------------------------------------
-- Models, arms, registry pointers, pricing
-- ---------------------------------------------------------------------
CREATE TABLE arms (
    arm_id          TEXT PRIMARY KEY,                          -- 'slm', 'mid', 'frontier-aoai-gpt', ...
    kind            arm_kind NOT NULL,
    hosting         arm_hosting NOT NULL,
    endpoint_ref    TEXT NOT NULL,                             -- k8s InferencePool name or provider config key
    regions         TEXT[] NOT NULL,
    enabled         BOOLEAN NOT NULL DEFAULT TRUE,
    supports_lora   BOOLEAN NOT NULL DEFAULT FALSE,
    supports_guided_json BOOLEAN NOT NULL DEFAULT FALSE,
    max_context     INT NOT NULL,
    timeout_ms      INT NOT NULL DEFAULT 30000,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Every versioned artefact; MLflow is the artefact store, this is the index used at runtime
CREATE TABLE artefacts (
    artefact_id        UUID PRIMARY KEY,
    kind               artefact_kind NOT NULL,
    name               TEXT NOT NULL,                          -- e.g. 'slm-base', 'adapter/acme/extraction'
    version            TEXT NOT NULL,                          -- semver or MLflow version
    arm_id             TEXT REFERENCES arms(arm_id),
    parent_artefact_id UUID REFERENCES artefacts(artefact_id), -- adapter → base, quantised → base
    task_family        TEXT,
    tenant_id          UUID REFERENCES tenants(tenant_id),     -- tenant-specific adapters
    uri                TEXT NOT NULL,                          -- blob/mlflow URI
    sha256             CHAR(64) NOT NULL,                      -- FR-SRV-006
    mlflow_run_id      TEXT,
    data_snapshot_hash CHAR(64),                               -- FR-LRN-006
    code_commit        CHAR(40),
    licence            TEXT,
    stage              lifecycle_stage NOT NULL DEFAULT 'candidate',
    model_card_uri     TEXT,
    created_by         TEXT NOT NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (kind, name, version)
);
CREATE INDEX artefacts_stage_idx ON artefacts(kind, stage);

CREATE TABLE price_book (
    price_book_version INT NOT NULL,
    arm_id             TEXT NOT NULL REFERENCES arms(arm_id),
    region             TEXT NOT NULL,
    pricing_basis      pricing_basis NOT NULL,
    input_per_mtok_usd        NUMERIC(18,8),
    output_per_mtok_usd       NUMERIC(18,8),
    cached_input_per_mtok_usd NUMERIC(18,8),
    node_hour_usd             NUMERIC(18,8),
    effective_from     TIMESTAMPTZ NOT NULL,
    effective_to       TIMESTAMPTZ,
    source             TEXT NOT NULL,                          -- contract ref or price sheet URL + date
    PRIMARY KEY (price_book_version, arm_id, region),
    CHECK ((input_per_mtok_usd IS NOT NULL AND output_per_mtok_usd IS NOT NULL) OR node_hour_usd IS NOT NULL)
);

-- ---------------------------------------------------------------------
-- Routing
-- ---------------------------------------------------------------------
CREATE TABLE routing_policies (
    policy_id        UUID PRIMARY KEY,
    workload         workload_type NOT NULL,
    policy_type      TEXT NOT NULL CHECK (policy_type IN ('static', 'linucb', 'thompson', 'neural', 'classifier')),
    artefact_id      UUID REFERENCES artefacts(artefact_id),   -- policy parameters
    static_table     JSONB,                                    -- for policy_type = 'static'
    feature_set_ver  TEXT NOT NULL,
    stage            lifecycle_stage NOT NULL DEFAULT 'candidate',
    ope_report_uri   TEXT,                                     -- FR-RTR-007
    created_by       TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (policy_type <> 'static' OR static_table IS NOT NULL)
);
-- At most one production policy per workload
CREATE UNIQUE INDEX routing_policies_one_prod ON routing_policies(workload) WHERE stage = 'production';

-- Hard rules evaluated before the learned policy (FR-RTR-002)
CREATE TABLE routing_pins (
    pin_id       UUID PRIMARY KEY,
    tenant_id    UUID REFERENCES tenants(tenant_id),           -- NULL = global
    task_id      UUID REFERENCES tasks(task_id),
    data_class   TEXT,
    pinned_arm   TEXT REFERENCES arms(arm_id),
    excluded_arms TEXT[] NOT NULL DEFAULT '{}',
    reason       TEXT NOT NULL,
    priority     INT NOT NULL DEFAULT 100,                     -- lower evaluates first
    expires_at   TIMESTAMPTZ,
    created_by   TEXT NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (pinned_arm IS NOT NULL OR cardinality(excluded_arms) > 0)
);

-- Adapter assignment: which adapter serves (tenant, task_family) on the slm arm, with traffic weights
CREATE TABLE adapter_bindings (
    binding_id   UUID PRIMARY KEY,
    tenant_id    UUID REFERENCES tenants(tenant_id),           -- NULL = shared adapter for the family
    task_family  TEXT NOT NULL,
    artefact_id  UUID NOT NULL REFERENCES artefacts(artefact_id),
    weight       REAL NOT NULL CHECK (weight BETWEEN 0 AND 1), -- set by release controller
    role         TEXT NOT NULL CHECK (role IN ('production', 'canary', 'shadow')),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, task_family, artefact_id)
);

-- ---------------------------------------------------------------------
-- Guardrails
-- ---------------------------------------------------------------------
CREATE TABLE guardrail_policies (
    tenant_id           UUID PRIMARY KEY REFERENCES tenants(tenant_id),
    injection_action    guard_action NOT NULL DEFAULT 'block',
    jailbreak_action    guard_action NOT NULL DEFAULT 'block',
    harmful_out_action  guard_action NOT NULL DEFAULT 'block',
    harm_severity_threshold INT NOT NULL DEFAULT 4 CHECK (harm_severity_threshold BETWEEN 0 AND 7),
    pii_entities        TEXT[] NOT NULL DEFAULT ARRAY['PERSON','EMAIL_ADDRESS','PHONE_NUMBER','CREDIT_CARD','IBAN_CODE','US_SSN','IN_AADHAAR','IN_PAN','IP_ADDRESS'],
    custom_blocklist    TEXT[] NOT NULL DEFAULT '{}',
    groundedness_sample REAL NOT NULL DEFAULT 0.05,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    version             INT NOT NULL DEFAULT 1
);

-- ---------------------------------------------------------------------
-- Evaluation and release
-- ---------------------------------------------------------------------
CREATE TABLE golden_sets (
    golden_set_id   UUID PRIMARY KEY,
    task_family     TEXT NOT NULL,
    version         TEXT NOT NULL,
    item_count      INT NOT NULL CHECK (item_count > 0),
    uri             TEXT NOT NULL,                             -- blob JSONL
    sha256          CHAR(64) NOT NULL,
    metric_spec     JSONB NOT NULL,                            -- metrics + thresholds (eval spec §4)
    frozen          BOOLEAN NOT NULL DEFAULT FALSE,
    created_by      TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (task_family, version)
);

CREATE TABLE eval_runs (
    eval_run_id      UUID PRIMARY KEY,
    candidate_id     UUID NOT NULL REFERENCES artefacts(artefact_id),
    baseline_id      UUID REFERENCES artefacts(artefact_id),
    golden_set_id    UUID NOT NULL REFERENCES golden_sets(golden_set_id),
    suite            TEXT NOT NULL,                            -- 'offline', 'safety', 'regression', 'long_context'
    status           eval_status NOT NULL DEFAULT 'queued',
    judge_artefact_id UUID REFERENCES artefacts(artefact_id),
    harness_commit   CHAR(40) NOT NULL,
    started_at       TIMESTAMPTZ,
    finished_at      TIMESTAMPTZ,
    report_uri       TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE eval_gate_results (
    eval_run_id   UUID NOT NULL REFERENCES eval_runs(eval_run_id) ON DELETE CASCADE,
    gate_id       TEXT NOT NULL,                               -- 'EG-1' ...
    metric        TEXT NOT NULL,
    candidate_val DOUBLE PRECISION,
    baseline_val  DOUBLE PRECISION,
    delta         DOUBLE PRECISION,
    ci_low        DOUBLE PRECISION,
    ci_high       DOUBLE PRECISION,
    margin        DOUBLE PRECISION,
    passed        BOOLEAN NOT NULL,
    PRIMARY KEY (eval_run_id, gate_id, metric)
);

CREATE TABLE releases (
    release_id       UUID PRIMARY KEY,
    artefact_id      UUID NOT NULL REFERENCES artefacts(artefact_id),
    replaces_id      UUID REFERENCES artefacts(artefact_id),
    scope            JSONB NOT NULL,                           -- {tenant_id?, task_family?, workload?}
    status           release_status NOT NULL DEFAULT 'pending',
    current_weight   REAL NOT NULL DEFAULT 0 CHECK (current_weight BETWEEN 0 AND 1),
    plan             JSONB NOT NULL,                           -- steps, durations, thresholds
    change_request   TEXT,                                     -- 'CR-0007'
    approved_by      TEXT,
    started_at       TIMESTAMPTZ,
    ended_at         TIMESTAMPTZ,
    rollback_reason  TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    version          INT NOT NULL DEFAULT 1
);

CREATE TABLE release_steps (
    release_id   UUID NOT NULL REFERENCES releases(release_id) ON DELETE CASCADE,
    step_no      INT NOT NULL,
    stage        TEXT NOT NULL CHECK (stage IN ('shadow', 'canary', 'ramp', 'full')),
    weight       REAL NOT NULL,
    started_at   TIMESTAMPTZ NOT NULL,
    ended_at     TIMESTAMPTZ,
    verdict      TEXT CHECK (verdict IN ('pass', 'fail', 'aborted')),
    evidence     JSONB,                                        -- SLO burn, quality signals at decision time
    PRIMARY KEY (release_id, step_no)
);

CREATE TABLE promotion_freezes (
    freeze_id   UUID PRIMARY KEY,
    scope       JSONB NOT NULL,
    reason      TEXT NOT NULL,                                 -- e.g. 'error budget burn 31% in 24h for artefact X'
    started_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    lifted_at   TIMESTAMPTZ,
    lifted_by   TEXT
);

-- ---------------------------------------------------------------------
-- Files and batches (OpenAI-compatible, FR-BAT-001)
-- ---------------------------------------------------------------------
CREATE TABLE files (
    file_id      TEXT PRIMARY KEY,                             -- 'file-<ulid>'
    tenant_id    UUID NOT NULL REFERENCES tenants(tenant_id),
    purpose      TEXT NOT NULL CHECK (purpose IN ('batch', 'batch_output', 'fine-tune', 'evals')),
    filename     TEXT NOT NULL,
    bytes        BIGINT NOT NULL,
    sha256       CHAR(64) NOT NULL,
    blob_uri     TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'processed',
    expires_at   TIMESTAMPTZ,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at   TIMESTAMPTZ
);

CREATE TABLE batches (
    batch_id          TEXT PRIMARY KEY,                        -- 'batch_<ulid>'
    tenant_id         UUID NOT NULL REFERENCES tenants(tenant_id),
    input_file_id     TEXT NOT NULL REFERENCES files(file_id),
    output_file_id    TEXT REFERENCES files(file_id),
    error_file_id     TEXT REFERENCES files(file_id),
    endpoint          TEXT NOT NULL CHECK (endpoint IN ('/v1/chat/completions', '/v1/embeddings')),
    completion_window TEXT NOT NULL DEFAULT '24h',
    status            batch_status NOT NULL DEFAULT 'validating',
    total_requests    INT NOT NULL DEFAULT 0,
    completed_requests INT NOT NULL DEFAULT 0,
    failed_requests   INT NOT NULL DEFAULT 0,
    shard_count       INT,
    metadata          JSONB,
    idempotency_key   TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    in_progress_at    TIMESTAMPTZ,
    finalizing_at     TIMESTAMPTZ,
    completed_at      TIMESTAMPTZ,
    expires_at        TIMESTAMPTZ NOT NULL,
    cancelled_at      TIMESTAMPTZ,
    version           INT NOT NULL DEFAULT 1,
    UNIQUE (tenant_id, idempotency_key)
);
CREATE INDEX batches_status_idx ON batches(status) WHERE status IN ('validating', 'in_progress', 'finalizing', 'cancelling');

CREATE TABLE batch_shards (
    batch_id       TEXT NOT NULL REFERENCES batches(batch_id) ON DELETE CASCADE,
    shard_no       INT NOT NULL,
    line_start     INT NOT NULL,
    line_end       INT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'running', 'done', 'failed')),
    attempts       INT NOT NULL DEFAULT 0,
    checkpoint_uri TEXT,
    worker_id      TEXT,
    lease_until    TIMESTAMPTZ,                                -- lease for at-most-one active worker
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (batch_id, shard_no)
);

-- ---------------------------------------------------------------------
-- Usage and cost (daily settled aggregates; per-request detail lives in the lakehouse)
-- ---------------------------------------------------------------------
CREATE TABLE usage_daily (
    usage_date        DATE NOT NULL,
    tenant_id         UUID NOT NULL REFERENCES tenants(tenant_id),
    task_name         TEXT NOT NULL,
    arm_id            TEXT NOT NULL REFERENCES arms(arm_id),
    region            TEXT NOT NULL,
    tier              TEXT NOT NULL,
    requests          BIGINT NOT NULL,
    cache_hits        BIGINT NOT NULL,
    input_tokens      BIGINT NOT NULL,
    output_tokens     BIGINT NOT NULL,
    cached_tokens     BIGINT NOT NULL,
    cost_usd          NUMERIC(18,8) NOT NULL,
    cost_basis        TEXT NOT NULL CHECK (cost_basis IN ('direct', 'allocated_settled')),
    frontier_equiv_usd NUMERIC(18,8) NOT NULL,                 -- same tokens at frontier price (savings calc)
    price_book_version INT NOT NULL,
    PRIMARY KEY (usage_date, tenant_id, task_name, arm_id, region, tier)
);

CREATE TABLE budget_alerts (
    tenant_id     UUID NOT NULL REFERENCES tenants(tenant_id),
    period        CHAR(7) NOT NULL,                            -- 'YYYY-MM'
    threshold_pct INT NOT NULL CHECK (threshold_pct IN (50, 80, 100)),
    fired_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, period, threshold_pct)
);

-- ---------------------------------------------------------------------
-- Feature flags, DSAR, audit
-- ---------------------------------------------------------------------
CREATE TABLE feature_flags (
    flag        TEXT NOT NULL,
    tenant_id   UUID REFERENCES tenants(tenant_id),            -- NULL = global default
    value       JSONB NOT NULL,
    updated_by  TEXT NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (flag, tenant_id)
);

CREATE TABLE deletion_requests (                               -- FR-ADM-003
    request_id    UUID PRIMARY KEY,
    tenant_id     UUID NOT NULL REFERENCES tenants(tenant_id),
    subject_key_hash CHAR(64) NOT NULL,                        -- HMAC of the tenant-supplied subject id
    status        TEXT NOT NULL DEFAULT 'received' CHECK (status IN ('received', 'in_progress', 'completed', 'failed')),
    stores_done   TEXT[] NOT NULL DEFAULT '{}',                -- 'redis', 'lakehouse', 'snapshots', 'blob'
    due_at        TIMESTAMPTZ NOT NULL,
    completed_at  TIMESTAMPTZ,
    created_by    TEXT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Append-only, hash-chained audit log (FR-ADM-001, NFR-AUD-001)
CREATE TABLE audit_log (
    seq            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    occurred_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    actor_kind     principal_kind NOT NULL,
    actor_id       TEXT NOT NULL,
    action         TEXT NOT NULL,                              -- 'tenant.update', 'release.promote', ...
    target_type    TEXT NOT NULL,
    target_id      TEXT NOT NULL,
    tenant_id      UUID,
    request_id     TEXT,
    before         JSONB,
    after          JSONB,
    reason         TEXT,
    change_request TEXT,
    prev_hash      BYTEA NOT NULL,
    row_hash       BYTEA NOT NULL                              -- sha256(prev_hash || canonical_json(row))
);
CREATE INDEX audit_log_tenant_time ON audit_log(tenant_id, occurred_at);

-- Enforce append-only
CREATE OR REPLACE FUNCTION audit_log_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'audit_log is append-only';
END $$;
CREATE TRIGGER audit_log_no_update BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_log_immutable();

-- Model-version usage index for FR-ADM-002 (written hourly from lakehouse)
CREATE TABLE tenant_model_usage_hourly (
    hour         TIMESTAMPTZ NOT NULL,
    tenant_id    UUID NOT NULL REFERENCES tenants(tenant_id),
    artefact_id  UUID NOT NULL REFERENCES artefacts(artefact_id),
    requests     BIGINT NOT NULL,
    PRIMARY KEY (hour, tenant_id, artefact_id)
);

-- Row-level security: admin API connects as role sopi_admin_api and sets app.tenant_id
ALTER TABLE tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE api_keys ENABLE ROW LEVEL SECURITY;
ALTER TABLE files ENABLE ROW LEVEL SECURITY;
ALTER TABLE batches ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_tasks   ON tasks   USING (tenant_id::text = current_setting('app.tenant_id', true) OR current_setting('app.role', true) = 'platform_admin');
CREATE POLICY tenant_isolation_keys    ON api_keys USING (tenant_id::text = current_setting('app.tenant_id', true) OR current_setting('app.role', true) = 'platform_admin');
CREATE POLICY tenant_isolation_files   ON files   USING (tenant_id::text = current_setting('app.tenant_id', true) OR current_setting('app.role', true) = 'platform_admin');
CREATE POLICY tenant_isolation_batches ON batches USING (tenant_id::text = current_setting('app.tenant_id', true) OR current_setting('app.role', true) = 'platform_admin');
