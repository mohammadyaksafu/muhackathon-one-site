# ADR 0003 — Hexagonal core: pure domain logic, adapters at the edge

- **Status:** accepted (all requirements; enforced in CI)
- **Date:** 2026-12-04

## Context
The same decisions (SLI, attribution, blast radius, the safety chain) must run on fixtures,
on live telemetry (the mesh lab), under an LLM or under rules, and be testable without a network.

## Decision
`app/core` holds pure functions and dataclasses — no I/O, no frameworks, no model SDKs.
Everything that talks to the world is an adapter behind a port: telemetry fixtures, the store,
reasoning (rules | OpenAI | Anthropic), remediation (simulated | local Git saga | GitHub PR),
speech, planner. `import-linter` contracts (`backend/.importlinter`) make it a build failure
for `app.core` to import adapters, the API, FastAPI, sqlite3 or an LLM SDK, and enforce
API → service → core layering.

## Consequences
- The live lab reuses the whole pipeline unchanged: it only adds a scenario adapter and a
  GitHub remediation adapter.
- An LLM can propose and explain but cannot change a number or skip a guard: those live in the core.
- Adapters are swappable at runtime from the console (shared store), with no restart.
