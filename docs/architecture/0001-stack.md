# 0001. Python 3.12 with uv, run locally against one Foundry project

Status: accepted, 2026-12-04

## Context

Version one proves the assessor's judgement before anyone relies on it ([brief](../plans/0001-product-brief.md)). It runs on a developer's machine against one Azure AI Foundry project in the company's Azure tenant, signed in with Entra ID, and its evaluations run in Foundry. One builder writes and runs it. Models are chosen later by evaluation, so the stack must not tie the code to one model.

## Decision

- Write the product in Python 3.12.
- Manage the interpreter, dependencies and lockfile with uv; run every command through `uv run`.
- Test with pytest, lint and format with ruff, type check with pyright.
- Call models and the Foundry project through `azure-ai-projects`; run evaluations through `azure-ai-evaluation`; sign in through `azure-identity` (record 0006).
- Ship one command-line tool, `bids`, run on a developer's machine against one Foundry project.
- Build no hosted service, web app or scheduled job in version one.
- Name the model deployment in configuration, never in code, so evaluations can compare models.

Topics the brief makes irrelevant for version one: there is no user interface beyond the command line, and no database beyond files and the Foundry project (record 0003).

## Options considered

- **TypeScript on Node:** the Foundry evaluation SDK and most evaluation tooling are Python first, and the builder works in Python.
- **pip and venv, or Poetry, in place of uv:** uv is one fast tool for the interpreter, the environment and a cross-platform lockfile; Poetry is slower and pip has no lockfile of its own.
- **A hosted service (a Foundry agent or a container app):** nothing in version one needs to run unattended, and hosting adds deployment, identity and cost before the judgement is proven.
- **LangSmith or another evaluation service:** data would leave the Azure tenant; Foundry evaluations keep it there.

## Consequences

- Easier: one language and one tool for the whole project; evaluation results land in the Foundry portal beside the model deployments.
- Harder: each person needs Python, uv, the Azure CLI and a role on the Foundry project to run anything real.
- Revisit when the assessor is good enough to run unattended (a digest or alerts), which needs a hosted runner.

## How it is checked

- Python version: `requires-python` in `pyproject.toml` and `uv sync` in the `test` job (#27, #28).
- pytest, ruff and pyright: the `test` job runs `uv run ruff check`, `uv run pyright` and `uv run pytest` on every pull request (#28).
- No hosted service, and the model deployment named only in configuration: review.
