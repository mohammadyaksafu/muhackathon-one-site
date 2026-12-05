# Changelog

All notable changes, grouped by release tag. Issues and pull requests are on GitHub.

## v1.0-live-lab — 2026-12-05
- **Live mesh lab** (#26): a GitHub repo drives a real Envoy sidecar through a GitOps sync; a commit
  that lowers the connection pool causes real 503 UO errors; the detector opens `INC-LAB-n` from live
  data; the bounded agent investigates; a field-level revert PR is opened and merged (human approval,
  or alone at L3 for a bot change); recovery is verified on fresh traffic.
- Part II reads the SLO objective and burn tiers from live config (#27, #32).
- Removed `githubaccount.txt` (#28, #33).
- ADRs, changelog and timeline (#29); API routes split into modules (#30); README rewritten with
  screenshots (#31).

## v0.3-agent — 2026-12-05
- Live LLM-planned agent: tool calling under code guardrails, refused steps recorded, rules fallback,
  loop detection, token budget from real usage, SSE live timeline, incident hand-off, replay (#23).
- Bangla console with an EN / বাংলা toggle (#24).
- Voice for Ask CHA-BAGAN: Edge TTS read-aloud, Whisper / browser speech input (#25).

## v0.2-part2 — 2026-12-04
- R7 real OpenTelemetry Collector with Prometheus, Loki, Tempo and Grafana (#8).
- R8–R14 advanced analysis: observe, correlate, attribute across four change sources, Git saga,
  cause + symptom verification, self-observability, learning and calibration (#9–#15).
- R15/R16 bounded agent and guardrails; R17 load-balanced API, worker and outbox (#16–#18).
- 14C resilience: query-path failover and fail-closed (#19).
- Hybrid ML layer M1/M2/M3 (#20). /mywork evidence page, API docs, judge Q&A (#21).
- pytest suite and CI/CD (#22).

## v0.1-core — 2026-12-04
- R1–R6: honest SLI with exclusions, attribution with evidence, blast radius and severity, recovery
  ladder with a safety chain, idempotent execution with history, failure drills and verified closure
  (#2–#7). FastAPI API, React console, Docker Compose.
