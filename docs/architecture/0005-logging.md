# 0005. Each run logs its counts and cost to its own folder; tender text and credentials stay out of logs

Status: accepted, 2026-12-04

## Context

The person who runs `bids` needs to know what a run did, what it cost and why it stopped. The brief caps every run on notices and spend and targets under £5 for a week of notices, read from the run log ([brief](../plans/0001-product-brief.md)). Tender text is bid content (record 0003), and a terminal is easily pasted into an issue or a chat.

## Decision

- Each run writes `runs/<run-id>/run.log` as JSON lines. It records the run id, the command and its options, the commit, the notice counts (read, kept by the rule filter, assessed, errors), tokens in and out, cost in GBP, and the cap that stopped the run, if any.
- Run ids sort by time, so the latest run is the last folder.
- The console prints run ids, notice ids, counts, cost and errors. It never prints tender text: no titles, descriptions, documents or reasons.
- Tender text is written only under `runs/` and to the Foundry project.
- Credentials, tokens, keys and connection strings are never logged or printed, at any level.
- When the model returns output that does not fit the schema, that notice gets verdict `error` with the reason, and the run carries on (#30).
- When a cap is reached the run stops, writes what it has, and says which cap stopped it (#30).
- Any other failure ends the run with a non-zero exit code and one line on the console saying what failed and what to do next. The full error goes to `run.log`.

## Options considered

- **Plain text logs:** easy to read, but the report and the evaluation runner would have to parse them for counts and cost.
- **Logging to Application Insights or Foundry tracing:** useful once something runs unattended; for local runs it adds setup and sends more text out of the machine than needed.
- **Printing titles on the console:** titles are public, but the rule is simpler to check if the console carries no tender text at all.

## Consequences

- Easier: cost and counts come straight from `run.log`; a console screenshot is safe to paste into a pull request.
- Harder: to see why a notice was judged as it was, open `runs/<run-id>/`.
- Revisit when a run is scheduled or hosted, which needs central logs and alerts.

## How it is checked

- Each run logs its id, counts, tokens and cost, and never a credential: #30's criteria and its tests.
- The bad-output and cap behaviour: tests in #30.
- No tender text on the console, and a non-zero exit with one line on other failures: review, and tests where a ticket asks for them.
