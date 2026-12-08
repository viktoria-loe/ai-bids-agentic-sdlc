# Glossary

Words Bids scanner uses with a particular meaning. One line each: the term, what it means here, and what it is not.

| Term | Means here | Is not |
| --- | --- | --- |
| Notice | One published record of a procurement on a source such as Find a Tender; we keep the latest release per procurement | The tender's documents, which a notice only summarises |
| Opportunity notice | A notice that invites suppliers to take part (Find a Tender types UK1 to UK4) | An award or contract notice, which reports a decision already made |
| Tender | The procurement opportunity a notice describes, with its documents | A bid: the company's response, which this tool never writes |
| Tender record | One line in a set: a notice's fields (id, source, title, buyer, CPV codes and more) and, if labelled, its label and reason | The source's raw response |
| Rule filter | The code step before the assessor that keeps a notice with an IT CPV code or a team word in its title, and gives every other notice verdict No | The assessor: it uses no model |
| Assessor | The model step that judges a tender against the team profile and gives a verdict, a score and reasons | The judge |
| Verdict | The assessor's answer for one tender: Yes, Maybe, No, or `error` when the model's output did not fit | A label, which is a person's answer |
| Label | A person's answer for a tender: Yes, Maybe, No or Fit but not bid, with a reason; Fit but not bid scores as Yes (record 0009) | A verdict |
| Label group | Where a labelled notice came from: `bid-on`, `no-bid` or `wrong-ask` (record 0009) | The label itself |
| Wrong ask | A tender that looks like a fit but asks for something the team does not deliver | A tender the team could deliver but chooses not to bid for (that is Fit but not bid) |
| Team profile | The description of what the team delivers that the assessor judges against; kept in `data/`, never committed | A capability statement for buyers |
| Golden set | Past tenders labelled by the team lead or builder; split into dev and hold-out | A list of tenders the team won |
| Traps set | Notices that look like the team's work (IT codes, AI words) but are wrong asks, labelled No; "Yes to wrong asks" is counted on them; split into dev and hold-out | Random No notices |
| Scanned set | Notices from real scans labelled by the builder or team lead, including a sample of turned-down notices; not split | The golden or traps sets, which hold confirmed labels and are split |
| Weeks set | Full weeks of Find a Tender opportunity notices, mostly unlabelled, used for cost, volume and finding new tenders to label | A labelled set; it is not split |
| Docs set | Notices with their public document packs, used to measure what the documents add to the assessor | Documents from internal stores, which are not used yet |
| Dev set | The part of the golden and traps sets used to compare a change before and after | The hold-out set |
| Hold-out | The part of the golden and traps sets kept back for the final check; run only with `bids eval --set holdout --final "<why>"`, logged and counted | A set to tune or compare changes on |
| Measure | One of the five numbers a run reports against the brief's targets, each defined in record 0009 | The judge's scores |
| Surfaced | The share of a measure's notices given Yes or Maybe, shown beside recall and Yes to wrong asks; it has no target | A measure |
| Judge | The LLM that checks the assessor's reasons in evaluations, pass or fail on Grounded and Matches; marked uncalibrated until #35 | The assessor |
| Run | One `bids` command's work, in its own folder `runs/<run-id>/` | An evaluation alone: `bids assess` makes runs too |
| Cap | A per-run limit on notices or on model spend; the run stops when it reaches either | The monthly budget |
| Judgement change | A change to the assessor's prompt, the team profile, its graph, the rubric, or the judge's prompt or model; `route:human`, with a dev-set run before and after (record 0004) | A code change that leaves the verdicts as they were |
| EOI | Expression of interest: telling a buyer the company wants to take part in a tender | Anything this tool does: a person decides and sends it |
