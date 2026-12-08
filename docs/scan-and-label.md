# Scan and label

How a week of real notices becomes labels and measures, until the golden set exists (#33). One labelled week is one round. Label and import one week before you start the next.

What you need: a checkout outside any synced folder, the team profile at `data/profile.md`, and the sign-in and settings in AGENTS.md under "How to verify work". Every command runs from the repository root. On Windows, where uv's launchers are blocked, run `uv run python -m bids` in place of `uv run bids`.

## The round

1. **Fetch the week.** The week must have finished; give its Monday.

   ```
   uv run bids fetch --week <monday>
   ```

   This writes `data/weeks/<monday>.jsonl` and prints the counts. If the file is already there from an earlier run, use it: do not fetch it again.

2. **Assess it.**

   ```
   uv run bids assess data/weeks/<monday>.jsonl
   ```

   This writes `runs/<run-id>/`, with `verdicts.jsonl` and `to-label.csv`. The run prints its run id and its cost.

3. **Label.** Open `runs/<run-id>/to-label.csv` and fill in `label`, `label_reason` and `labeller` on:

   - every row with verdict Yes or Maybe
   - every row marked `sample` (a random few the rule filter or the assessor turned down)

   Fill in `label_group` only for a clear wrong ask: label No, group `wrong-ask`. Leave it empty otherwise. The labeller is `builder` or `team lead`. How to judge a row is under "How to label" below. Save the file as CSV UTF-8. You may read the notices through any aid you like, as long as the labels end up in `to-label.csv`.

4. **Import the labels into the scanned set.**

   ```
   uv run bids label import runs/<run-id>/to-label.csv --from data/weeks/<monday>.jsonl --set scanned
   ```

   Rows with no label are skipped, so you can import part-way and again at the end; rows already imported unchanged are counted as unchanged. To change a label you imported earlier, add `--replace`.

5. **Evaluate on the scanned set.**

   ```
   uv run bids eval --set scanned
   ```

   This runs the assessor again on every labelled row, three times, with the profile as it is now, and writes the measures to the run's `report.md`.

6. **The team lead's check.** See "The team lead's step" below.

7. **Record the counts.** Add the round to `docs/context.md`: counts only, as "What may be written down" says.

## How to label

- **Judge the notice alone, as the assessor reads it:** title, buyer, CPV codes, value, deadline, notice type and description. Do not open the buyer's documents: getting them usually means registering interest, which the buyer sees. What documents add is measured separately (#36).
- **Yes, Maybe or No,** as record 0009 defines them. Maybe means worth a person's look, but the notice alone cannot settle it.
- **A Maybe says what the notice left out.** End its reason with `Missing: <terms>`, using one or more of these six terms, separated by commas: team size, tech stack, scope, duration, security clearance, value. Free text goes before it.

  ```
  Builds a case management system; could be a product purchase. Missing: scope, tech stack
  ```

- **Areas the team covers only partly** are judged by the rules for them in the team profile, so the labeller and the assessor judge them the same way. Unless the profile says No, such a notice is possible: label it Maybe and say why. If a row raises an area the profile has no rule for, add the rule to the profile first, then label.
- **Write every reason in your own words,** pointing at something in the notice.

## The team lead's step

The team lead checks only two kinds of row from the builder's round: the Yes labels, and the clear wrong asks (No, group `wrong-ask`).

- Rows the team lead agrees with also go into the golden set (Yes) or the traps set (No, `wrong-ask`), with `team lead` as labeller. Copy `to-label.csv`, keep only the agreed rows of one kind, set `labeller` to `team lead`, and import each copy:

  ```
  uv run bids label import <agreed-yes.csv> --from data/weeks/<monday>.jsonl --set golden
  uv run bids label import <agreed-wrong-asks.csv> --from data/weeks/<monday>.jsonl --set traps
  ```

- Maybes and other Nos stay in the scanned set only.

## Comparing a change on the scanned set

Until the dev set exists, a change to the profile or the prompt may be compared on the scanned set: `bids eval --set scanned` before and after, then `bids eval --compare`. The pull request (or, for a profile change, the ticket) says it was compared on scanned. Record 0004 has the rule, and why scanned rows never go to hold-out.

## What may be written down

Labels, reasons, titles, buyers and verdict text stay in `data/` and `runs/` (record 0003). `docs/context.md`, pull requests and tickets get counts only:

- notices labelled, by label and labeller, and how many of them were sample rows
- how often each `Missing` term was used
- from the private scoping notes' shortlist of the brief's sample week: how many are in the week file and labelled, and how many are not in it
- the eval's measures, the label counts they rest on, and its cost
