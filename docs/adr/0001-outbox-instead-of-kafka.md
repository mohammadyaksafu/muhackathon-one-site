# ADR 0001 — Transactional outbox and a worker instead of Kafka

- **Status:** accepted (R5, R17)
- **Date:** 2026-12-04

## Context
A remediation must happen **once**, even when a request is retried, an API instance dies
mid-request, or two instances receive the same click. The system has two stateless API
instances behind nginx and one worker. The expected volume is a few actions per hour.

## Decision
The API writes the incident change, an `outbox` row and a history event in **one SQLite
transaction**, keyed by an idempotency key (unique). A separate worker claims rows with
claim-by-update and a lease, applies them through the Remediation port, and marks them done.
A row whose worker dies is reclaimed after the lease; a replayed key returns the original outcome.

## Alternatives
- **Kafka / a broker:** gives a durable log, but the hard part — "state change and message
  are written together" — still needs an outbox or two-phase commit. It adds a cluster to run,
  for a volume of a few messages per hour.
- **Apply inside the request:** a crash between "applied" and "recorded" duplicates or loses actions.

## Consequences
- Exactly-once effect per key without new infrastructure; easy to demo (stop the worker,
  actions queue, the "queue age" alert fires; start it, the queue drains).
- Throughput is bounded by one SQLite writer — fine here; swap the store for Postgres
  (`SELECT … FOR UPDATE SKIP LOCKED`) if volume grows. The port boundary keeps that change local.
