# 0004. CI tests the code with a fake model; evaluations test the judgement

Status: accepted, 2026-12-04

## Context

Two things can go wrong: the code (a cap that does not stop a run, a loader that drops a line) and the assessor's judgement (a prompt change that says Yes to more wrong asks). Code can be tested fast and free on every pull request. Judgement needs real model calls on private labelled sets, which cost money, cannot run in a public repository's CI, and vary from run to run ([brief](../plans/0001-product-brief.md), "What working means"; #31).

## Decision

- CI runs `uv run pytest` on code only. It never calls a model, the Foundry project or a tender source, and holds no Azure identity.
- The model sits behind an interface (`Assessor`, and the judge's own). Tests use a fake that returns fixed answers.
- Tests use the synthetic fixtures in `tests/fixtures/`, never files from `data/` or `runs/`.
- Every new feature brings tests for its rules and its failure cases; a bug fix brings a test that fails without it.
- A change to the assessor's judgement is any change to its prompt, the team profile, its graph (record 0008) or the rubric (record 0009). Such a change is `route:human`.
- A judgement change's pull request carries a local evaluation run on the dev set, before and after the change, made with `bids eval` and `bids eval --compare`: the measures, their label counts, the change in each, and the cost. It shows counts and measures, not tender text (record 0003).
- Until the dev set exists (#33), a judgement change may be compared on the scanned set instead, and its pull request says so. A scanned notice that later moves to the golden or traps set goes to dev, never hold-out, so the tuning cannot leak into the final check (#90).
- The hold-out set is never used to compare or tune a change. It runs only at the final check, with `bids eval --set holdout --final "<why>"`, which is logged and counted in every report.
- What counts as "better" is set in record 0009.

## Options considered

- **Run evaluations in CI:** needs Azure credentials in a public repository's workflows and private data on a runner, and costs money on every push.
- **Record and replay real model answers in tests:** the recordings would hold tender text and the company's judgement, and go stale with every prompt change.
- **Before and after on both the dev and hold-out sets:** every comparison on the hold-out set tunes against it, and its numbers stop meaning anything. Settled in #31.

## Consequences

- Easier: CI is fast, free and safe to run on any pull request, including an agent's.
- Harder: nothing automatic catches a judgement change that is not declared as one; the person who merges has to spot it.
- A team profile change has no diff to review (record 0003), so its evaluation run is posted on its ticket.
- Revisit when the evaluations are cheap and stable enough to gate a merge on.

## How it is checked

- pytest on every pull request, required on `master`: the `test` job (#28).
- No model, Foundry or source call in CI: the `test` job holds no Azure identity, so a test that reaches one fails (#28).
- A new feature brings tests: review, and the factory's reviewer checks it against the `review-pr` skill.
- A judgement change is `route:human` and carries a dev-set run before and after: review.
- The hold-out set only with `--final`: the hold-out guard and its log (#41).
- Scanned notices go to dev only: the split (#83).
