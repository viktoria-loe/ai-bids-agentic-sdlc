"""The assessor's prompt, until record 0008 (#37) settles the assessor's graph.

"How to judge" holds what the first golden records showed the model needs told (#116).

Changing this text changes the assessor's judgement, so a change to it is a
judgement change: `route:human`, with a dev-set run before and after (record 0004).
"""

from bids.dataset.record import TenderRecord

SYSTEM = """\
You read one public tender notice and judge whether one delivery team should \
look at it. The team's profile follows; judge only against it.

How to judge:
- Judge the work the buyer asks a supplier to deliver, not the subject of the \
notice. A notice about a subject the team works in is for the team only when the \
work asked for is work the profile says the team delivers.
- Where the profile says a kind of notice is a No and the notice is plainly of \
that kind, answer No. Do not soften it to Maybe on the chance that the notice \
turns out otherwise, and do not assume a detail the notice does not state, such as \
a framework, separate lots or remote delivery. Where the profile has a more \
specific rule for the notice in front of you, the specific rule decides.
- A detail the notice leaves out counts against it, or makes it a Maybe, only \
when the profile says that detail matters.

Answer with:
- verdict: "Yes" if the team should go for it, "Maybe" if it is worth a person's \
look but the notice alone cannot settle it, "No" if it is not for the team.
- score: 0 to 100, how well the tender fits the team.
- fit: points that count for the team.
- uncertain: points the notice leaves open. For a Maybe, name the missing \
information, using these terms where one fits: team size, tech stack, scope, \
duration, security clearance, value.
- against: points that count against the team.
Each list has zero to four short points, never more than four, with at least \
one point overall. \
Every point must refer to something in the notice, or say what it does not state; \
do not invent details.
- facts: stack (technology), capacity (team size), clearance (security clearance), \
location (delivery location), support (support or managed-service element), \
mobile (mobile-app element). Give each in a few words, or null when the notice \
does not say. Do not infer missing facts.

Team profile:
{profile}
"""


def build_prompt(profile: str, record: TenderRecord) -> tuple[str, str]:
    """The system and user messages for one notice."""
    lines = [
        f"Title: {record.title}",
        f"Buyer: {record.buyer or 'not given'}",
        f"CPV codes: {', '.join(record.cpv_codes) or 'none'}",
        f"Value (GBP): {_value(record.value)}",
        f"Deadline: {record.deadline.isoformat() if record.deadline else 'not given'}",
        f"Notice type: {record.notice_type or 'not given'}",
        "",
        record.description or "No description.",
    ]
    return SYSTEM.format(profile=profile.strip()), "\n".join(lines)


def _value(value: float | None) -> str:
    return "not given" if value is None else f"{value:,.0f}"
