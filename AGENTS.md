# AGENTS.md

This repository is built by agents and tended by people. Read this file first: it is a map, and the detail lives where it points.

## What this repository is

- **The product:** the bids scanner, which reads public tender notices and suggests the ones the team could deliver. Its brief is `docs/plans/0001-product-brief.md`.
- **How work arrives:** as GitHub issues. One ticket becomes one pull request. A person and an agent grill each feature into tickets, and a person triages each ticket before it is ready. The ticket holds the plan for its piece of work.
- **Stack and commands:** Python 3.12 with uv, pytest, ruff and pyright, as record 0001 (`docs/architecture/0001-stack.md`) decides. The commands are under "How to verify work".

## How to work a ticket

1. Read the ticket, its parent feature issue if it has one, and the decision records in `docs/architecture/` that touch it.
2. Open a draft pull request. Its description lists one goal per acceptance criterion, as a checklist (the pull request template has the sections).
3. For each goal: write the failing test first, implement, run the checks, tick the goal, commit.
4. Before handing over, verify: put evidence for every acceptance criterion into the pull request (commands run and their real output, screenshots where it is a UI change).
5. Write the handoff in the pull request: what changed, the evidence, and anything still uncertain.
6. If a goal needs a decision you cannot make from the plan, or a check still fails after you have tried two different fixes for the same failure, stop: say in the pull request (and on the ticket, if you can comment there) what you tried and what you need, and swap the ticket's label to `status:blocked`. If you cannot change labels, a person will. A lint or format failure is never a reason to stop: fix it (`uv run ruff format`, `uv run ruff check --fix`, or by hand, such as splitting a long line) and run the checks again.

## Scope

- Stay within the ticket's files in scope and its risk tier.
- Found work outside the ticket? File a new issue labelled `origin:agent` and `status:triage` with what you found, where, why it is out of scope and how to reproduce it. Search open issues first and comment on a duplicate instead.
- Learned or decided something the docs do not say yet (a fact from a call or research, a decision, an answered question)? Record it with the `record-learning` skill, in the same pull request.
- Add found work to the current pull request only if the ticket cannot be finished without it, it stays within the ticket's files and risk tier, and it changes no behaviour the plan did not ask for. List it under "Scope added" in the pull request.

## This repository is public

Anyone can read what is committed here, and every issue, pull request and comment. Write so that is fine.

- Name the role, not the person: "the team lead", "a bid manager", "the bids function".
- Describe an internal system or a supplier by what it does: "the bid tracker", "a paid search service", not its product or company name.
- Leave out customers, prices, margins and other commercially sensitive detail about the company.
- No bid data: notices copied from a source, labels, reasons, the team profile or run output ([record 0003](docs/architecture/0003-data.md)).
- What needs the real names stays in the team's private notes. Refer to them by what they are ("the scoping notes, kept privately"), never by link.

## Files agents do not edit

These are factory files. Propose a change in an issue instead.

- `AGENTS.md`, `CLAUDE.md`, `.claude/`
- Everything under `.github/`: workflows, `merge-policy.yml`, `CODEOWNERS`, `dependabot.yml`, the issue and pull request templates, and review instructions
- `.github/skills/`: synced from the factory repository and overwritten on every sync (in the factory repository itself, they are the source)

A pull request that touches any of these always goes to a person to merge. If a Copilot pull request changes anything under `.github/`, its checks also wait for a person to approve them.

## Review

- The factory's reviewer (`agentic-sdlc-reviewer`) reviews every pull request against the `review-pr` skill. Its blocking findings are review threads, and none may be left open at merge.
- Answer every open review thread: fix it, or say "won't fix" and why. Where you cannot reply inside a thread, answer them all in one pull request comment, naming each thread and the commit that fixes it.
- Leave every thread for the reviewer to resolve: it does so once it has checked the fix.
- On a Copilot pull request the factory asks for the fixes itself, for at most three rounds; after that a person decides.
- Never merge a pull request yourself. The merge gate merges tier 0 after its hold; a person merges the rest. Anyone can add the `hold` label to stop an automatic merge.

## How to verify work

Run every command through uv, from the repository root. The `test` check runs the same ones on every pull request.

- Install: `uv sync --locked` (fails if `uv.lock` is out of step with `pyproject.toml`; add dependencies only with `uv add`, record 0007)
- Build: none; nothing is packaged, and `uv sync` installs the project into `.venv`
- Lint and type check: `uv run ruff check`, `uv run ruff format --check` and `uv run pyright`
- Tests: `uv run pytest` (tests never call a model, the Foundry project or a tender source, record 0004)
- Run locally: `uv run bids assess <file>`, such as `uv run bids assess tests/fixtures/notices.jsonl`. A real run calls the model, so it needs:
  - `BIDS_FOUNDRY_ENDPOINT` (the Foundry project endpoint) and `BIDS_MODEL_DEPLOYMENT` (a deployment priced in `src/bids/assess/defaults.toml`), set in the shell
  - the team profile at `data/profile.md` (never committed; see `data/README.md`)
  - `az login`, then `az account set --subscription <the Foundry resource's subscription>`. The sign-in uses the `az` account's tenant and ignores `AZURE_TENANT_ID`. A token from another tenant fails with "Token tenant … does not match resource tenant".

On Windows where endpoint protection blocks uv's own launchers ("Access is denied"): install Python 3.12 from python.org, set `UV_PYTHON_PREFERENCE=only-system`, and run the tools as `uv run python -m ruff`, `uv run python -m pyright`, `uv run python -m pytest` and `uv run python -m bids assess <file>`.

In a folder synced by OneDrive, `uv add` can fail with "Access is denied" while it reinstalls the project: run `uv add --no-sync <package>`, then `uv sync`.

Build and type errors are always fixed, never skipped or silenced.

## Where things live

| Path | What it holds |
| --- | --- |
| `docs/plans/` | The product brief |
| `docs/context.md` | Facts the product depends on: data sources, outside services, today's process (the `record-learning` skill keeps it) |
| `docs/architecture/` | Architecture notes and decision records |
| `.github/ISSUE_TEMPLATE/agent-task.yml` | The ticket form |
| `.github/pull_request_template.md` | The pull request sections: goals, evidence, handoff |
| `.github/merge-policy.yml` | What may merge without a person |
| `.github/workflows/` | The factory's workflows: each one here calls its logic in the factory repository at `stable` (in the factory repository, the `factory-*.yml` files beside it) |
| `.github/skills/review-pr/` | The reviewer's rubric |
| `.github/instructions/` | Review instructions that Copilot tools read |
| `.github/skills/` | The skills, synced from the factory repository; do not edit |

## Things agents get wrong here

The gardeners add entries here from the weekly review. Keep each to one line, with the fix.

- _None yet._
