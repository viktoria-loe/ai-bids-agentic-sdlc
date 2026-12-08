# Context

Facts Bids scanner depends on that are not decisions, terms or the brief: the tender sources and their data, buyer portals, how bids run today, and the evaluation platform. The `record-learning` skill keeps this file current. Terms are in the [glossary](architecture/glossary.md), choices in the [decision records](architecture/), and direction in the [brief](plans/0001-product-brief.md).

## Tender sources

Find a Tender is the backbone. Since the Procurement Act 2023 went live on 24 Feb 2025, it carries every UK tender notice above £12,000 (central government) or £30,000 (other bodies). Its data is free, structured, needs no key, is published under the Open Government Licence v3, and goes back to January 2021.

What it misses: framework call-offs, invitation-only and small contracts, and Scottish below-threshold work. A call-off under a framework (G-Cloud, Digital Outcomes and other government frameworks) goes only to suppliers on that framework, so no public feed shows most of them before award. The company receives those as a framework supplier.

| Source | What it covers | Machine-readable? | For version one |
| --- | --- | --- | --- |
| [Find a Tender](https://www.find-tender.service.gov.uk/apidocumentation/1.0/GET-ocdsReleasePackages) | All UK Procurement Act notices above the thresholds, except Scottish below-threshold | OCDS API, no key, about 12 requests per 2 minutes, no keyword search | Yes: the backbone |
| [Contracts Finder](https://www.contractsfinder.service.gov.uk/apidocumentation/Notices/1/GET-Published-Notice-OCDS-Search) | Voluntary and older-regime notices: academies, parish councils, prime contractors | OCDS search API, no key | Later, to fill gaps |
| [Public Contracts Scotland](https://data.open-contracting.org/en/publication/39) | Scottish notices, including below threshold from £50,000 | OCDS API and bulk files | Later, if Scottish buyers matter |
| [Sell2Wales](https://www.gov.wales/procurement-act-2023-welsh-digital-platform-html) | Welsh notices, also published on Find a Tender | API and bulk; the open-data copy stops in March 2026 | No: duplicates Find a Tender |
| [Digital Outcomes](https://redirect.contractawardservice.gca.gov.uk/digital-outcomes/opportunities) | Call-offs for suppliers on the Digital Outcomes framework | Web page only | Later, if the company is on the framework |
| [G-Cloud 15](https://www.gca.gov.uk/agreements/RM1557.15) | No opportunity notices: buyers pick from the catalogue or invite a shortlist | None | Not a source |
| Buyer portals | Portal-only notices, and the tender documents | No feeds | No (see Buyer portals) |
| Paid aggregators | Claim every source, including portal-only notices | Varies; reuse is limited by licence | No (brief, open questions) |

Whether Find a Tender misses tenders the team would want is still to be measured against the notices the bids function receives (brief, open questions).

Source: the builder's research, 1 to 2 Dec 2026, from the pages linked above.

## What the notices look like

- **Volume.** A 3-hour window on 1 Dec 2026 held more than 100 releases. Of the first 100, 17 were tender notices, 7 planning and 62 awards; 81 were under the Procurement Act. The sample week in the brief held 597 opportunity notices.
- **Early notices buy time.** Pipeline (UK1), preliminary market engagement (UK2) and planned procurement (UK3) notices come before the tender notice (UK4). Watching them answers the team hearing too late.
- **One tender, several ids.** The same procurement can arrive as a UK3 and later a UK4 under different ids. Keep the latest release per procurement, and match on buyer and title too.
- **Filter locally.** The API has no keyword search, and its `stages=tender` filter dropped Procurement Act notices in a test. Fetch the whole feed and filter in our own code. A week took 45 calls, in 6-hour windows, one call every 10 seconds.
- **CPV codes are weak alone.** The 2008 vocabulary has no codes for cloud or AI work, and buyers code inconsistently ([GCA guide](https://www.gca.gov.uk/news/what-are-cpv-codes-a-guide-for-public-procurement)). IT work sits under divisions 72 (IT services) and 48 (software). Use the codes as one signal beside the text.
- **Body-text keywords are noise.** Words like "portal" and "integration" appear in submission instructions; a keyword rule on the body let 154 notices through in the sample week, mostly noise. Title words work better: two of the notices worth a look had no IT CPV code.
- **Most IT notices are purchases.** A learning platform, a health and safety system, rostering software: the rules pass them, so the assessor has to ask whether the buyer wants something built or bought.
- **Documents are rarely in the feed.** In a sample of 8 tender notices, 7 only linked to the buyer's portal. Some buyers publish the full pack openly; where the link opens without a login, the tool can read it.
- **History to test on.** The [Open Contracting data registry](https://data.open-contracting.org/en/publication/41) publishes cleaned Find a Tender data back to 2021 as CSV and JSON. [Kingfisher Collect](https://kingfisher-collect.readthedocs.io/en/latest/spiders.html) has open-source collectors for these sources.

Source: the builder's tests against the Find a Tender API, 1 to 2 Dec 2026, and the pages linked above.

## The first real week

The week of 23 Nov 2026 (Monday to Sunday, UK time), run through `bids fetch --week 2026-11-23` and then `bids assess` with `gpt-5.4-mini`, on 8 Dec 2026. Counts only.

| Step | Count |
| --- | --- |
| Releases read | 2,425, in 46 calls over 451 seconds |
| Opportunity notices kept | 666: UK1 42, UK2 199, UK3 22, UK4 403 |
| Dropped | 1,759: UK7 898, UK6 346, UK5 98, UK12 52, UK10 22, UK11 19, UK15 11, UK9 2, UK14 1, and 310 with no notice type |
| Merged as repeats | 91 |
| Written to the week file | 575 |
| Kept by the rule filter | 82: UK1 6, UK2 41, UK3 3, UK4 32 |
| Assessed | 82, no errors: Yes 9, Maybe 45, No 28 |
| Model cost | £0.0757 (64,462 tokens in, 9,302 out), in 153 seconds |

- **Cost is far under target.** About £0.08 for the week against the £5 target (record 0009), so three repeats, the LLM judge and reading documents all fit.
- **Early notices are a third of the week.** UK1 to UK3 were 263 of the 666 opportunity notices, and half of what the rule filter kept (50 of 82). Reading the notice type from planning documents (#93) is what brings them in.
- **The older-regulation releases are many.** 310 releases had no notice type, which here means notices under the older regulations, dropped by design (record 0010). Whether some are opportunities the team would want is for the coverage check (#76).
- **The assessor hedges.** Maybe was 45 of the 82 it assessed, more than Yes and No together. Labelling (#90) will show whether those are worth a look or noise.
- **Against the brief's sample week** (597 opportunity notices, 106 kept by the rules, 17 worth a look, 5 strong): this week kept 666 opportunity notices, 575 after merging repeats, and the rule filter kept 82. The sample was a different window (releases updated 24 to 30 Nov), counted by a one-off script before repeats were merged, so the gap is no sign of a fault. The assessor's 9 Yes and 45 Maybe are not yet comparable with the sample's 17 and 5, which were a first reading during scoping, not labels.

Source: the builder's run of `bids fetch` and `bids assess` at commit `6617f98`, 8 Dec 2026 (#75).

## Buyer portals and documents

Finding tenders can be automated; fetching their documents stays with a person. The Procurement Act requires tender documents to be free and online, linked from the notice, but every portal puts them behind a personal login and a "register interest" click (what the bids function calls an EOI). In a competitive flexible procedure, later-stage documents go only to suppliers who pass the first stage ([guidance](https://www.gov.uk/government/publications/procurement-act-2023-guidance-documents-define-phase/competitive-tendering-procedures-html)).

| Portal | One login, many buyers? | Getting documents | Automation in the terms |
| --- | --- | --- | --- |
| [Find a Tender / Central Digital Platform](https://www.gov.uk/government/publications/procurement-act-2023-short-guides/central-digital-platform-factsheet-html) | One organisation, many users | None here: notices link to the buyer's portal | Open API to read; crawling that "impairs or disrupts" is banned |
| [ProContract](https://procontract.due-north.com/SiteInformation/TermsAndConditions) | Yes | Register interest; the buyer may restrict it | Logins "strictly personal"; documents only for that procurement |
| [Delta eSourcing](https://www.delta-esourcing.com/suppliers/) | Yes | The access code from the notice; some buyers accept interest first | Bans any "page-scrape, robot, spider" (clause 13.1) and passing data on |
| In-Tend | Probably, on the new platform | Express interest; the buyer may have to accept | Not found |
| Atamis | No: one account per buyer | Register interest; every download logged with user and time | Not found |
| Jaggaer (several public-sector instances) | No: one account per instance | Express interest; call-offs by invitation | Not found |
| Mercell / EU-Supply | Yes | Document list public, split into open and after-interest files | Not found |
| Sell2Wales | Not stated | Record interest; often redirects to eTenderWales | No commercial reuse of any part of the service |
| eTendersNI | One organisation, unlimited users | Express interest, then the documents tab | Not found |

- Accounts are free and take minutes to an hour. Registering interest is not binding (ProContract: it "does not amount to you submitting a bid"), but the buyer sees the company's name.
- Most portals know a supplier by company name, number or DUNS, so a second company account is blocked or a duplicate: a person is added as a user of the company's account instead.
- Registration on the Central Digital Platform is needed to bid, not to download.
- Unconfirmed: the terms of In-Tend, Atamis, Jaggaer, Mercell and eTendersNI.

Source: the portals' supplier guides and terms, read by the builder, 2 Dec 2026, linked above.

## How bids run today

A notice reaches the account manager for the buyer, not the team that would deliver the work, so technical teams see it late.

1. **Discover.** The bids function runs saved searches on a paid search service, filtered to technology areas. Results land in a central mailbox.
2. **Circulate.** The notices are forwarded, probably by hand, as a daily email to sector leads, sector managers, overlay teams and some heads of practice.
3. **Request.** Someone on the list, usually the account manager, picks a notice and asks the bids function to bid, through a form.
4. **Register.** The bids function creates the bid in its tracker, with a lead bid manager and the account manager. A document folder is created for every bid, EOI or not.
5. **Qualify.** The account manager reviews the scope and confirms whether to bid. Notices are often thin, and account managers rarely have time to read each in full.
6. **Gather documents.** The bid manager downloads the tender pack into the bid's folder. Clarification answers are public to every bidder and are saved there too.
7. **Bring in teams.** The bid manager, or an overlay team, picks the delivery teams; how varies bid to bid.
8. **Prepare and approve.** Pricing, executive approval and peer review.
9. **Outcome.** The result and any loss reason are recorded. Buyers often give no reason, and a loss may show only at contract award.

What this means for the product:

- **The right reader of a technical notice is the delivery team.** Account managers mostly supply pricing and the customer-relationship answers on technical bids.
- **An EOI commits the company to little.** It registers on the buyer's portal that the company may bid, and usually unlocks the full documents; the company can still decline once it sees them. Not every tender needs one.
- **The real scope arrives late.** Core documents often appear only after an EOI, so a judgement on the notice alone works from a summary.
- **Clarification time is lost in the queue.** The window to ask the buyer questions is often about a week, and a notice can wait days before the delivery team sees it.
- **The company's pre-bid assessment** covers technical capability, resource availability, skills gaps, commercial viability, subcontracting and bid quality. The assessor covers the first three; the rest stay with people.

Source: conversations with the bids function and the team lead, 30 Nov to 4 Dec 2026, and the company's bid process guidance. The notes are kept privately because they name people and internal systems.

## The evaluation platform

Evaluations run in an Azure AI Foundry project (brief, constraints). The scoring stays in our own code, so preview features can change without breaking it.

| Feature | Status | Use here |
| --- | --- | --- |
| Code-based custom evaluators | GA | Verdict match, misses, Yes to wrong asks, stability: plain code we own and test |
| Run comparison | GA | Prompt or model A against B, with a baseline |
| Rubric evaluators, including task-level rubrics | Preview (24 Nov 2026) | Whether the assessor's reasons match the label's reason |
| Human annotation | Preview (24 Nov 2026) | The team lead rates and corrects verdicts on traces, which become dataset items |
| Versioned datasets, evaluation workflows, CI failure thresholds (azd extensions) | Preview (Oct 2026) | Track dataset versions; fail on a score drop |

Source: [Foundry at Ignite 2026](https://devblogs.microsoft.com/foundry/whats-new-in-microsoft-foundry-ignite-2026/), [Foundry, September 2026](https://devblogs.microsoft.com/foundry/whats-new-in-microsoft-foundry-september-2026/), [Foundry, March 2026](https://devblogs.microsoft.com/foundry/whats-new-in-microsoft-foundry-mar-2026/), [custom evaluators](https://learn.microsoft.com/azure/foundry/concepts/evaluation-evaluators/custom-evaluators), [comparing results](https://learn.microsoft.com/azure/foundry/how-to/evaluate-results); read 3 Dec 2026.
