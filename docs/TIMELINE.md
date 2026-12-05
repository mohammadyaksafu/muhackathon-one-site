# Build timeline

Times are Bangladesh Standard Time (UTC+6). Commits link the work to issues and releases.

| When | Milestone | What was built | Commits |
|---|---|---|---|
| Dec 4, 11:10–12:54 | v0.1-core | Problem study, R1–R4 core, lifecycle, API, UI, Docker; LLM reasoning adapter and auth; first Part II pass | `cf42604` `1489430` `fb33520` `ac221c0` |
| Dec 4, 15:19–18:06 | v0.1-core | backend/frontend split, Log Analyzer, chatbot, simulator; learning from human triggers; scores and decision trace | `727e4c7` `2de1607` `5141fa2` `284d00e` |
| Dec 4, 18:59 | v0.2-part2 | Hybrid ML layer (M1 embeddings, M2 classifier, M3 change intent) with its verify script | `70902a3` … `d047406` |
| Dec 4, 20:25–21:23 | v0.2-part2 | R17 worker + outbox, live adapter swap, real Git saga, own telemetry; API docs; teammate's login PR #1 merged; /mywork | `bb39b95` `684d196` `f70b193` |
| Dec 4, 22:55–23:58 | v0.2-part2 | Remaining requirements (live SLO, drills, human checkpoints, budgets, 14C); Grafana; walkthroughs; pytest + CI/CD | `4cef193` `ed43e1a` `44306a1` `3659e05` |
| Dec 5, 00:08 | v0.2-part2 | Technical Q&A PDF for judges | `4f3de76` |
| Dec 5, 05:24–05:46 | v0.3-agent | Live LLM-planned agent with streaming, Bangla console; teammate's TTS branch merged | `5c8ab27` `7e016df` `8f240b2` |
| Dec 5, 06:35 | v1.0-live-lab | Live mesh lab: Git commit → real Envoy failure → detect → agent → revert PR → verify | `ae3ee4b` |
| Dec 5 | v1.0-live-lab | Issues for every requirement; PRs #32–#36 (live SLO in Part II, cleanup, ADRs, route split, README) | PRs |

**Next (team):** polish the console on mobile, an AI-limitations card, AI vs rule on the fx-rates trace-owner trap.
