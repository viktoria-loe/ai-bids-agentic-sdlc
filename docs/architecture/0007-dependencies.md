# 0007. Dependencies come in through uv with a lockfile; a new AI framework needs record 0008

Status: accepted, 2026-12-04

## Context

Agents add dependencies easily, and each one is code the product runs with the builder's Azure sign-in. The assessor's shape, including whether it uses an agent framework, is still to be decided in record 0008 (#37). Record 0001 fixes the base: uv, pytest, ruff, pyright, `azure-ai-projects`, `azure-ai-evaluation` and `azure-identity`.

## Decision

- Add a dependency only with `uv add` (or `uv add --dev` for tools), so it lands in `pyproject.toml` and `uv.lock`.
- Commit `uv.lock`. CI installs from it and fails when it is out of step with `pyproject.toml`.
- Dependabot keeps the `uv` dependencies up to date, beside the GitHub Actions it already covers.
- A pull request that adds a dependency says in its description what it is for and why the standard library or an existing dependency will not do.
- Model calls go through `azure-ai-projects`. No other model SDK is added directly.
- A new AI or agent framework (such as LangChain, LangGraph, Semantic Kernel or Microsoft Agent Framework) comes in only through record 0008, or a later record that supersedes it.
- A dependency with a known vulnerability, or a licence the dependency review flags, does not come in.

## Options considered

- **No lockfile:** installs would drift between the builder's machine, CI and an agent's environment.
- **An allow-list of packages:** safe, but slows every small change; review plus the dependency review check is enough for one builder.
- **Allowing any framework a ticket finds useful:** the assessor would grow a framework by accident before its graph is decided.

## Consequences

- Easier: every environment installs the same versions; updates arrive as Dependabot pull requests.
- Harder: Dependabot pull requests need someone to merge them.
- Revisit when record 0008 chooses a framework, which this record then names.

## How it is checked

- `uv.lock` committed and in step: `uv sync --locked` in the `test` job (#27, #28).
- Dependabot for `uv`: the `uv` ecosystem in `.github/dependabot.yml` (#28).
- Vulnerable or flagged dependencies: the `dependency-review` check on every pull request.
- A reason for each new dependency, no other model SDK, and no AI or agent framework outside record 0008: review.
