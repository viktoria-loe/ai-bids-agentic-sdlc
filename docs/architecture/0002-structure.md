# 0002. One package, `src/bids/`, in four parts that call one way

Status: accepted, 2026-12-04

## Context

The product does four things: fetch notices from sources, hold them as datasets, assess each one, and evaluate the assessor ([brief](../plans/0001-product-brief.md)). The assessor is the part that matters, and it must be testable and evaluable without a live source or network. Agents copy what they find, so the layout has to say where each piece goes.

## Decision

- All product code lives under `src/bids/`, in four packages and the command's two entry points:
  - `sources/`: fetching notices from outside, such as the Find a Tender API, and writing them as datasets
  - `dataset/`: the tender record, loading and saving sets, labels, and the dev and hold-out split
  - `assess/`: the rule filter, the `Assessor` interface and its implementations, prompts and caps
  - `evals/`: the measures, the LLM judge, reports and the Foundry upload
  - `cli.py`: the `bids` command; it parses arguments and calls the packages, and holds no logic of its own
  - `__main__.py`: `python -m bids`, for machines that block the `bids` launcher; it only calls `cli.main` (#58)
- `assess/` imports nothing from `sources/`. The assessor works only on records from `dataset/`.
- `dataset/` imports nothing from `sources/`, `assess/` or `evals/`.
- `evals/` may import from `dataset/` and `assess/`; nothing imports from `evals/` but `cli.py`.
- Only `cli.py` imports from every package.
- `tests/` mirrors `src/bids/`: the tests for `src/bids/assess/caps.py` are in `tests/assess/test_caps.py`. Shared test data lives in `tests/fixtures/`.

## Options considered

- **A flat package:** quick to start, but nothing stops the assessor reaching into a source, and agents would add files anywhere.
- **Separate installable packages per part:** clean boundaries, but too much ceremony for one builder and one command.
- **Packages by command (`assess`, `eval`, `fetch`):** the dataset code would be shared by all three and belong to none.

## Consequences

- Easier: the assessor can be tested and evaluated on fixtures with no network; a new source touches only `sources/`.
- Harder: anything the assessor needs from a source must first become a field on the tender record in `dataset/`.
- Revisit if record 0008 (the assessor's graph) needs a part that fits none of the four.

## How it is checked

- `assess/` imports nothing from `sources/`, and the other import rules: a layering test, `tests/test_layering.py`, reads each module's imports and fails on a forbidden one (#27).
- The four packages exist under `src/bids/`: #27's criteria.
- `cli.py` holds no logic, and `tests/` mirrors `src/bids/`: review.
