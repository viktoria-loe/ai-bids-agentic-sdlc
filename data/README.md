# data/

The sets the assessor and its evaluations run on, and the team profile. Everything here stays on your machine and in the Foundry project. **Nothing in `data/` but this README is committed** ([record 0003](../docs/architecture/0003-data.md)): `.gitignore` ignores the rest. Fetch the sets from the Foundry project before a real run.

Each set is a JSONL file: one tender record per line, with the fields of `TenderRecord` in `src/bids/dataset/record.py`. `id`, `source` and `title` are required. `label` is one of Yes, Maybe, No or Fit but not bid, and `label_group` is one of `bid-on`, `no-bid` or `wrong-ask` ([record 0009](../docs/architecture/0009-rubric-and-scoring.md)). The words are in the [glossary](../docs/architecture/glossary.md).

| File | Set | What it holds |
| --- | --- | --- |
| `golden.jsonl` | Golden | Past tenders labelled by a person, with a reason and a label group where known. |
| `traps.jsonl` | Traps | Notices that look like the team's work but are wrong asks: each labelled No, group `wrong-ask`. |
| `scanned.jsonl` | Scanned | Notices from real scans, labelled by the builder or team lead (`labeller` says which); not split. |
| `split.jsonl` | Assignments | One line per id with `id`, `part` and `assigned_on`, written by `bids set split` and retained even when a record is removed. |
| `dev.jsonl` | Dev | The dev share of the golden and traps sets, written by `bids set split`. Changes are compared on it. |
| `holdout.jsonl` | Hold-out | The rest of the golden and traps sets, written by `bids set split` and kept back. Run only with `bids eval --set holdout --final "<why>"`, which is logged ([record 0004](../docs/architecture/0004-tests.md)). |
| `weeks/<week-start>.jsonl` | Weeks | One file per week of Find a Tender opportunity notices, named by the week's Monday (`2026-11-30.jsonl`). Mostly unlabelled; not split. |
| `notices/<id>.jsonl` | Notices | One record for the latest release of a Find a Tender opportunity notice (UK1 to UK4), named by the requested notice id; the record's `id` is its procurement id (`ocid`). Not split. |
| `docs.jsonl` | Docs | Notices with public document packs; each record's `document_paths` point into `docs/<id>/`. Not split. |
| `docs/<id>/` | Docs | One notice's public documents. |
| `profile.md` | Team profile | What the team delivers, which the assessor judges against. |

`bids set split` reads golden, traps and scanned (missing files count as empty),
and sends new scanned ids to dev to avoid contaminating hold-out. It refuses an
existing hold-out id found in scanned. See [record 0011](../docs/architecture/0011-dev-and-holdout-split.md).

Run `uv run bids set check` to check golden, traps, dev and holdout, or
`uv run bids set check <name>` to check one record set in `data/` (for example,
`scanned`). It checks duplicate and overlapping ids, required golden/traps labels
and reasons, traps being No / `wrong-ask`, and label/group compatibility.
For dev and holdout it compares complete records with today's golden, traps and
the assignments in `split.jsonl`, including the scanned/hold-out safeguard.
Missing assignments or stale outputs require `uv run bids set split`; checking
never changes files. Missing golden and traps count as empty in the default
check, as in the split. An explicitly named set must exist; the default check
requires both split outputs to exist.
It prints counts by label and group (including unlabelled and no group), and
reports failures with ids, never notice text. Any failure exits non-zero.

Run `uv run bids runs` to see run counts and costs, with totals by command and ISO week.

To add labels from a scan, fill in the label fields in its `to-label.csv`, including the
turned-down rows marked `sample=yes`, then run
`uv run bids label import runs/<run-id>/to-label.csv --from <source-notices.jsonl> --set scanned`.
The source is the JSONL file assessed in that run. The team lead's confirmed rows move
to golden or traps, as appropriate; import those rows into the relevant set.

Tests never read this folder. They use the made-up notices in `tests/fixtures/` ([record 0004](../docs/architecture/0004-tests.md)).

Fetch individual notices with `uv run bids fetch --notice <link-or-id> [<link-or-id> ...]`,
then run `uv run bids assess data/notices/<id>.jsonl` as on any set.
All notices are fetched before any file is written. Existing files require `--replace`,
which warns that earlier runs may no longer rescore or compare.
