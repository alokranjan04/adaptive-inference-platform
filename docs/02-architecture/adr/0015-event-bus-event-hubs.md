# ADR-0015: Event Hubs (Kafka API) as the event bus

- **Status:** Proposed · **Date:** 2026-12-05

## Decision
The gateway publishes events using a Kafka client to Azure Event Hubs (Kafka endpoint); Event Hubs Capture or a Spark/Databricks structured-streaming job lands them in Delta bronze tables. Locally, Redpanda substitutes with no code change. Service Bus is used only for batch job commands (needs per-message lock/ack semantics).

## Consequences
At-least-once delivery: consumers dedupe on `event_id`.
