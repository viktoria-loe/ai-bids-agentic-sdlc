# 0009. The assessor is scored by five code measures against people's labels, with an uncalibrated LLM judge beside them

Status: accepted, 2026-12-04

## Context

The brief sets five targets for the assessor and says this record defines each formula ([brief](../plans/0001-product-brief.md), "What working means"). The evaluation runner (#31) computes them as code evaluators (#39), runs a simple LLM judge (#45), and compares runs before and after a change on the dev set (record 0004). The sets are small, 30 to 50 labelled tenders to start, so one notice moves a measure by two or three points. A right answer has to be fixed before anyone tunes the assessor, or the measures follow the tuning.

## Decision

### Labels and how they score

A label is a person's answer for a tender; a verdict is the assessor's ([glossary](glossary.md)).

| Label | Means | Scores as |
| --- | --- | --- |
| Yes | The team should go for it | Yes |
| Maybe | Worth a person's look; the notice alone cannot settle it | Maybe |
| No | Not for the team, for a reason the tender shows | No |
| Fit but not bid | The tender fits, but the team passed for a reason the tender does not show (capacity, timing) | Yes |

- Fit but not bid scores as Yes, because the assessor judges fit from the tender and cannot see the team's capacity or timing.
- A verdict agrees with a label when they are the same after this mapping. There is no part credit.
- A verdict of `error` never agrees, is never a Yes, and is counted in every report.
- A notice with no label is left out of every measure but stability, and counted as unlabelled.

### Label groups

Each labelled notice may carry a group, which says where it came from:

| Group | Label | Where |
| --- | --- | --- |
| `bid-on` | Yes | Tenders the team bid for |
| `no-bid` | No, or Fit but not bid when the reason is not in the tender | Tenders in the team's area that it did not bid for |
| `wrong-ask` | No | Tenders that look like a fit but ask for something the team does not deliver; every notice in the traps set |

A wrong ask is a labelled notice in group `wrong-ask`, in the golden or the traps set.

### The five measures

Each eval runs the assessor 3 times (#31). Recall on Yes, Yes to wrong asks and agreement are computed on each repeat and averaged over the repeats. Each measure reports the number of notices it rests on, never notice-repeats.

| Measure | Base: the notices counted | Formula, per repeat | Target (brief) |
| --- | --- | --- | --- |
| Recall on Yes | Labelled notices that score as Yes (Yes or Fit but not bid) | verdict Yes ÷ base | At least 90% |
| Yes to wrong asks | Notices in group `wrong-ask` | verdict Yes ÷ base | At most 20% |
| Agreement with the labels | All labelled notices | verdict agrees with label ÷ base | At least 80% |
| Stability | All notices assessed, labelled or not | notices with the same verdict in all 3 repeats ÷ base (across repeats, not per repeat) | At least 90% |
| Cost per week of notices | The assessor's model calls | cost per notice that reached the model, for one repeat, × notices that pass the rule filter in a week | Under £5 |

- **Surfaced:** beside recall and Yes to wrong asks, every report also shows the same share counting Yes or Maybe. It has no target; it shows a drift into Maybe.
- **Stability:** an `error` in any repeat makes that notice unstable. With fewer than 3 repeats, stability is "not measured".
- **Cost per week:** "a week" is the number of notices that passed the rule filter in the latest weeks-set run, or 106 (the brief's sample week) until a weeks set exists. A run on the weeks set measures it directly, as its cost for one repeat. The judge's cost is reported beside it but not counted in it.
- A measure with a base of 0 is "no labelled notices", never 0% or 100%.

### The LLM judge

- The judge answers two questions about each notice, each pass or fail with a one-line reason:
  - **Grounded:** is every reason the assessor gives supported by the tender's text, with nothing invented?
  - **Matches:** do the assessor's reasons make the same point as the labeller's reason?
- It runs on the first repeat only: Grounded on every assessed notice, labelled or not, and Matches only when a label reason exists. A judge that needs labels cannot help before labelling (#31).
- Each question is reported as a pass rate with the number of notices it rests on, marked "uncalibrated" until judge calibration (#35) checks it against a person's own ratings.
- Its prompt lives in `src/bids/evals/prompts/judge.md`, committed, and holds no bid content.
- Its model is the Foundry deployment named in `BIDS_JUDGE_DEPLOYMENT`. It is never the same deployment as the assessor's, and every report names it.
- The judge's model is **gpt-5.4** (decided in #101, 11 Dec 2026). Of the Foundry project's deployments, it is the only one that can serve: gpt-5.4-mini is the assessor's, and the two model routers pick a model per call, so their cost cannot be priced in advance and they may route to the assessor's own model. Evidence, counts only:

  | Run | Grounded | Matches | Judge cost | Run time |
  | --- | --- | --- | --- | --- |
  | `scanned`, 39 notices, 3 repeats | 10.3% (39) | 4.0% (25) | £0.1083 of £0.3446 | 5 min; the first repeat, with the judge, 2 min 35 s against about 1 min 15 s for each later repeat |
  | Week of 30 Nov 2026, unlabelled, 112 assessed | 28.6% (112) | not asked (0 labels) | £0.2584 of £0.6516 | 9 min 15 s; the first repeat, with the judge, 6 min 26 s |

  The judge made no errors. Its pass rates are low because of how its questions are framed, not because of the model: it judges profile-based reasons without seeing the profile, and fails Matches when the assessor makes the labeller's point and others too. #115 fixes the framing; until then its pass rates are not read as a measure of the assessor.
- Changing the judge's prompt or model is a judgement change (record 0004).

### When a change is better

- A change is compared on the dev set, before and after, with `bids eval --compare` (record 0004).
- One notice's worth of a measure is 1 ÷ its base.
- A change is better when no quality measure (recall on Yes, Yes to wrong asks, agreement, stability) gets worse by more than one notice's worth, and either at least one gets better by more than one notice's worth or cost per week falls. For Yes to wrong asks, worse means higher.
- Cost need not hold when quality improves, but it must stay under £5 a week.
- Judge scores are reported and read, but do not decide "better" while they are uncalibrated.
- When the dev set says better, the hold-out set is run once with `bids eval --set holdout --final "<why>"`. Meeting the brief's targets there is the team lead's decision to use the assessor; the hold-out result is never used to tune.

## Options considered

- **Part credit when Maybe meets Yes or No:** agreement would stop being the share the brief describes, and a half-right Maybe would hide real disagreement.
- **Counting Maybe as Yes in the targets:** a Maybe does reach a person, but the assessor could pass both targets by saying Maybe to everything. The surfaced figure shows this without changing the targets.
- **Wrong asks from the traps set only:** the team lead's own wrong-ask group is the best evidence of what the team does not deliver, so it counts too.
- **The majority verdict over repeats:** simpler to read, but a notice that flips once would look as good as one that never flips.
- **A judge scale of 1 to 5:** finer, but an uncalibrated judge is less consistent on a scale than on pass or fail.
- **Strict hold on every measure:** with 30 to 50 notices one notice is noise, so a strict rule would reject most real changes; and a better model may cost more while staying under target.

## Consequences

- Easier: every measure has a formula #39 can test against hand-worked answers, and a change has one rule to pass.
- Harder: a label imported without a group never counts as a wrong ask, so labels made after the fact need a group to count there.
- A small dev set still gives wide margins: one notice in 15 is nearly 7 points. The label counts in every report show how firm each number is.
- Revisit when the judge is calibrated (#35), which could let it gate "better", or when the sets are large enough to use a statistical test in place of the one-notice margin.

## How it is checked

- Each formula, the label mapping, `error` handling, a base of 0 and stability below 3 repeats: known-answer tests in #39.
- The judge's two questions, first repeat only, reasoned notices only, its model differing from the assessor's, and "uncalibrated" in the report: tests in #45.
- The rule for "better" applied to a change: review, reading the `bids eval --compare` output in the change's pull request (record 0004).
- The hold-out set run only with `--final`: the hold-out guard (#41).
