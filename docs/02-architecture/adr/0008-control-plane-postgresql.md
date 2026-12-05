# ADR-0008: PostgreSQL for the control plane; Delta lakehouse for events

- **Status:** Accepted · **Date:** 2026-12-05

## Context
Control-plane data (tenants, keys, policies, registry pointers, releases, batch jobs, audit) is relational, low-volume, needs transactions and constraints. Request events are high-volume, append-only and analytical.

## Decision
Azure Database for PostgreSQL Flexible Server (zone-redundant HA, cross-region read replica) for the control plane, with migrations managed by Alembic. Request/feedback/decision events go to Event Hubs → ADLS Gen2 Delta tables (bronze/silver/gold). Redis holds only derived, expendable state (caches, counters, breaker state). MLflow (Azure ML registry) holds model artefacts and lineage.

## Alternatives
Cosmos DB (no relational constraints, cost unpredictability for joins); storing events in PostgreSQL (does not scale to 100B tokens/month of events).

## Revisit when
Control-plane write rate > 2k/s sustained, or multi-region write requirement appears.
