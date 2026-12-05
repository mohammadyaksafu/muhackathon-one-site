# ADR 0002 — SQLite in WAL mode as the shared store

- **Status:** accepted (R5, R17)
- **Date:** 2026-12-04

## Context
Two API instances and a worker need one consistent store for incidents, history, the outbox,
idempotency keys, trajectories and live configuration (autonomy, SLO override, kill switch).
The deployment is a single VPS with Docker Compose.

## Decision
One SQLite database on a shared Docker volume, `journal_mode=WAL`, `busy_timeout` set, short
transactions. All access goes through `app/adapters/store.py`, the only module that knows SQL.

## Alternatives
- **Postgres:** the right choice for many writers or many hosts; one more service to operate
  and back up, with no benefit at this scale on one host.
- **In-memory state per instance:** breaks the moment the load balancer switches instance.

## Consequences
- Readers never block the writer; both API instances and the worker see the same state at once
  (the live SLO change and the kill switch take effect everywhere without a restart).
- Single host only. The store is an adapter behind a port, so moving to Postgres changes one module.
