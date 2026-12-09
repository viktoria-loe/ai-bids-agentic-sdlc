# 0011. Keep dev and hold-out assignments stable

Status: accepted, 2026-12-09

## Context

Golden and traps records need a fixed-seed split (record 0003). The hold-out is
for the final check, not tuning (record 0004). A scanned record may already have
been used to tune judgement, so it must not enter the hold-out.

## Decision

`bids set split` reads golden, traps and scanned, treating missing files as empty.
It refuses unlabelled golden or traps records. It stores one dated assignment per
id in `data/split.jsonl`, including assignments for records subsequently removed
from the inputs. A part never changes, including when a label or group changes.
If any assigned hold-out id is also in scanned, it refuses without writing:
a person must decide what to do.

New golden or traps ids also in scanned go to dev, even if this unbalances a
stratum. A stratum is a label and group together; no group is a separate value.
For other new ids, count current records in each part of the stratum. Start with
new ids in id order and shuffle them with the seed in `[split]` in
`src/bids/assess/defaults.toml`. Assign each to the smaller part, choosing a
seeded random part when counts are equal. Scanned ids are assigned first.
Balance is best effort: scanned records and relabelling can leave a difference
greater than one, corrected only by future assignments. The console reports
counts by stratum and the number newly assigned.

The command rewrites dev and hold-out from current golden and traps records in
one replacement per file. It leaves out removed ids but keeps their assignments.
Each file is replaced separately; the three files are not a single transaction.

Source: [#33 Q5 and Q12](https://github.com/viktoria-loe/ai-bids-agentic-sdlc/issues/33),
and the builder's decision on [#105](https://github.com/viktoria-loe/ai-bids-agentic-sdlc/pull/105), 9 Dec 2026.

## Options considered

- **Re-shuffle every run:** a new record or changed label could move existing
  hold-out records into dev and leak the final check.
- **Hash the id:** stable without a ledger, but cannot ensure near-balanced
  strata in small sets and cannot record an assignment date.

## Consequences

- Assignments survive additions and relabelling; a hold-out cannot silently move.
- Balance may be uneven, especially when scanned records enter golden or traps.
- The assignment ledger must be kept alongside the sets; losing it loses the
  history protecting the hold-out.

## How it is checked

Synthetic tests cover stable reruns and additions, scanned precedence and
conflict refusal, relabelling, and refreshing the output sets.
