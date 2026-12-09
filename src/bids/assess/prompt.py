"""The assessor's prompt: a placeholder until record 0008 (#37) and the team profile (#32).

Changing this text changes the assessor's judgement, so a change to it is a
judgement change: `route:human`, with a dev-set run before and after (record 0004).
"""

from bids.dataset.record import TenderRecord

SYSTEM = """\
You read one public tender notice and judge whether one delivery team should \
look at it. The team's profile follows; judge only against it.

Answer with:
- verdict: "Yes" if the team should go for it, "Maybe" if it is worth a person's \
look but the notice alone cannot settle it, "No" if it is not for the team.
- score: 0 to 100, how well the tender fits the team.
- fit: points that count for the team.
- uncertain: points the notice leaves open. For a Maybe, name the missing \
information, using these terms where one fits: team size, tech stack, scope, \
duration, security clearance, value.
- against: points that count against the team.
Each list has zero to four short points, with at least one point overall. \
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
