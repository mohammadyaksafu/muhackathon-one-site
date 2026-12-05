# PROMPTS

The user prompts that produced this branch (`feature/real-world-ui-and-demo-data`), kept verbatim, with the requirement each one mapped to. The companion file [`CHANGES.md`](CHANGES.md) documents what was actually built against each request.

---

## Prompt 1 — the task

> [GitHub token removed] *(personal access token used to clone/push; redacted from history — see the security note below)*
>
> https://github.com/mohammadyaksafu/muhackathon-one-site
>
> create a new brach,
>
> make those changes
>
> 1. make UI and other things REAL world and accoridng to the rules
>
> 2. currently only showing scenario, but make it like how user willl use it,
>
> 3. use demo data and to make it works well,
>
> push my prompts and a doc where u made changes and what u changed clearly,
>
> overall make the system useful
>
> and push and commit in the new brach with standard commit massage , dont commit everyhting in one go

### How each part was satisfied

| Requested | Delivered |
| --- | --- |
| "create a new branch" | `feature/real-world-ui-and-demo-data` off `main` |
| "make UI and other things REAL world and according to the rules" | Operator-first console (incident board, filters, guidance, BST timestamps, audit trail) checked against the problem statement's Section 15 deliverables, Section 16 role/FAQ constraints and the R1–R17 requirements matrix; all behavior verified against the live pipeline before commit |
| "currently only showing scenario, but make it like how user will use it" | The console now opens on a seeded incident board as the SRE would see it at 02:05; scenario letters are replaced by a "Replay a scenario" catalog with titles/blurbs/watch-fors; incident detail shows next-step guidance per lifecycle state |
| "use demo data and to make it works well" | `app/demo_data.py` seeds 8 incidents idempotently on first API startup, walks INC-A and INC-B through the full R1–R6 lifecycle (approve → execute → verify → close by the demo SRE) and leaves C/F awaiting approval and D/E/G/H escalated so there is real work on the board; `/reset-demo` restores it |
| "push my prompts and a doc where u made changes" | This file + [`CHANGES.md`](CHANGES.md) |
| "standard commit message" | Conventional Commits (`feat(backend): …`, `feat(ui): …`, `docs: …`) |
| "don't commit everything in one go" | Three separate commits: backend, frontend, docs |

### Security note on the token

The GitHub personal access token supplied in the prompt was used only for `git clone` / `git push` of this repository over one work session. It is **not** written to any file, commit or branch in the repo (the existing `githubaccount.txt` in the repo root contains a username only, not the token). The token has been removed from this document on merge to `main`; it must be revoked, since it was pushed on the original branch. The repository's own `README` already carries the applicable rule: never paste API keys in chat or commit them; put them in git-ignored `.env` files.
