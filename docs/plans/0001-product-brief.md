# Bids scanner: product brief

Bids scanner reads public tender notices and tells a delivery team which ones it could deliver, and why. Version one proves the judgement before anyone relies on it: an assessor checks each notice against the team's profile, and evaluations score the assessor against the team lead's own labels.

## Problem

Public sector tenders reach the company through a central bids function. Account managers pick out the ones for their sectors, and the delivery team that would do the work hears late, or not at all.

- **Notices are many and thin.** In a sample week on Find a Tender (24 to 30 Nov 2026) there were 2,181 procurements, 597 of them opportunity notices. A rule filter on IT codes and title words kept 106; a read of those found 17 worth the team's look, 5 of them strong.
- **The team is brought in unevenly.** It saw no tenders for two months, then three in one week.
- **Late involvement eats the time the team needs.** The window to ask a buyer clarification questions is often about a week. A notice can wait days before the team sees it, leaving one day to read the documents, decide and write the questions.
- **Search finds notices but does nothing with them.** The paid search service the bids function uses matches keywords and filters. A bid manager still finds the original notice, works out how to register interest and downloads the documents by hand. That service ends in February 2027; its replacement is billed per seat, with a free aggregator beside it, and its team searches are still keyword based as far as we know.
- **Ruling a tender out is slow.** Reading the documents to decide a tender is not a fit can take a person half a day.

What a missed fit costs is not counted today (see open questions).

## Users

| Role | How many | The task they do today | What changes for them |
| --- | --- | --- | --- |
| Team lead | 1 | Hears of tenders when brought in, then reads the documents to judge fit | Labels sample tenders, reads the assessor's verdicts and the evaluation results, and decides when the assessor is good enough to use |
| Builder | 1 | None: the tool does not exist | Runs the assessor and the evaluations locally, labels outputs after the fact, and changes the prompt, profile and graph with evaluation evidence |

Later users, not in version one: the bids function, which would receive suggested tenders to register interest in, and the rest of the delivery team, who would read a short list.

## What working means

The targets are met on the hold-out set, which is never used for tuning. Every evaluation run also reports the measures on the dev set, to compare a change before and after it. Record 0009 defines each formula.

| Measure | Today | Target for the first version | How we count it |
| --- | --- | --- | --- |
| Recall on Yes | Not measured | At least 90% | Share of tenders labelled Yes that the assessor says Yes to |
| Yes to wrong asks | Not measured | At most 20% | Share of tenders labelled as a wrong ask that the assessor says Yes to |
| Agreement with the labels | Not measured | At least 80% | Share of tenders where the verdict matches the team lead's or builder's label |
| Stability | Not measured | At least 90% | Share of tenders given the same verdict in 3 of 3 runs |
| Cost per week of notices | None: no model used | Under £5 | Model cost of assessing a full week of Find a Tender opportunity notices, from the run log |

Baseline: the rule filter alone keeps 106 of 597 opportunity notices in the sample week, of which 17 (16%) are worth a look.

## Scope

**The first version does:**

- Load tender notices from local JSONL datasets: golden, traps, weeks and docs
- Fetch a week of notices from the Find a Tender API into the weeks set
- Filter notices with rules, then have the assessor give each one a verdict, a score and reasons, judged against the team profile
- Score the assessor on labelled sets with code evaluators and a simple LLM judge, locally and in Azure AI Foundry
- Report each run: verdicts, scores, tokens and cost

**It does not:**

- Send a digest or alerts: the judgement has to be proven first
- Triage bids already tracked internally: that needs internal data access and an answer on the AI policy
- Log in to buyer portals or fetch locked documents: portal terms forbid automated access, and the accounts belong to the company
- Register interest in a tender: that speaks for the company, so a person decides
- Calibrate the LLM judge against a person's ratings: a later feature (#35)
- Run as a hosted service: local runs are enough to prove it

**It never:**

- Commits bid data, labels or the team profile to this repository, which is public
- Stores or logs credentials or API keys
- Registers interest, submits anything or contacts a buyer
- Runs past its usage limits: every run has a cap on notices and on model spend, and stops when it reaches either

## Constraints

- **Data:** datasets and runs live in the gitignored `data/` and `runs/` folders and in the Foundry project. Public notices and public document packs come first. Tender documents from internal stores are not used until the AI policy question below is answered.
- **Where it runs:** on a developer's machine, against one Azure AI Foundry project in the company's Azure tenant, signed in with Entra ID.
- **Tools it must fit with:** Azure AI Foundry evaluations; the [Find a Tender OCDS API](https://www.find-tender.service.gov.uk/apidocumentation), which needs no key, is published under the Open Government Licence v3 and allows about 12 requests every 2 minutes.
- **Models:** chosen by evaluation, not fixed here. Once the skeleton and the evaluation runner work, several models are compared on quality and cost.
- **Usage limits:** a cap per run on notices and on model spend, and a monthly budget (the figure is an open question).
- **Dates:** the walking skeleton is green by 15 Dec 2026.
- **People:** one builder; the team lead and builder label tenders, and the team lead judges the results.

## Open questions

| Question | Owner | Needed by |
| --- | --- | --- |
| What is the monthly model budget, and what are the default caps per run? | Team lead | #30 (`bids assess`) |
| When is the first evaluation on the hold-out set due? | Team lead | Before the first `--final` run on the hold-out set (#41) |
| What does the company's AI policy allow a model to read in tender documents? | Security or data owner | Before #36 uses documents that are not public |
| Can the tool use the bids function's new search service (billed per seat, from February 2027), its free aggregator, or the internal notices email as a source? | Team lead, with the bids function | Before sources beyond Find a Tender |
| Can past bids be exported with their outcomes, to build the golden set? | Team lead, with the bids function | #33 (dataset tools) |
| What does a missed fit cost, and how many are missed a month? | Team lead | Before version two |
| Does Find a Tender carry every UK tender in our categories, including Scotland and Wales? | Builder | #34 (fetcher) |

## Sources

- Scoping call, #21. The notes are kept privately because they name people, internal systems and customers.
- A conversation with the bids function on 4 Dec 2026 about its search services, kept with the scoping notes.
- Setup decisions, grilled on 3 Dec 2026: tickets #23 to #37.
- [Find a Tender API documentation](https://www.find-tender.service.gov.uk/apidocumentation)
