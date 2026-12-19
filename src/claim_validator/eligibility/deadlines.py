import calendar
import math
import re
from datetime import date, timedelta

from claim_validator.models import Claim, ClauseKind, Policy
from claim_validator.schemas import ConditionVerdict

_DEADLINE = re.compile(
    r"\b(?:within|no\s+later\s+than)\s+(\d{1,3})\s+(hours?|days?|weeks?|months?)\s+"
    r"(?:of|after|from|following)\s+(?:the\s+)?"
    r"(?:incident|loss|event|damage|discovery|occurrence|accident)\b",
    re.IGNORECASE,
)


_ONES = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}
_TENS = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}
_UNITS = {"hour": "hour", "day": "day", "week": "week", "month": "month"}


def parse_deadline_amount(text: str) -> int | None:
    """A whole number written in digits or in words up to ninety-nine, else None."""
    cleaned = text.strip().lower().strip("()")
    if cleaned.isdigit():
        return int(cleaned) or None
    words = cleaned.replace("-", " ").split()
    if len(words) == 1:
        return _ONES.get(words[0]) or _TENS.get(words[0])
    if len(words) == 2 and words[0] in _TENS and words[1] in _ONES and _ONES[words[1]] < 10:
        return _TENS[words[0]] + _ONES[words[1]]
    return None


def normalize_deadline_unit(text: str) -> str | None:
    """hour, day, week or month from the unit as written (singular or plural), else None."""
    return _UNITS.get(text.strip().lower().rstrip("s"))


def _add_months(start: date, months: int) -> date:
    index = start.month - 1 + months
    year, month = start.year + index // 12, index % 12 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def _deadline_date(incident: date, amount: int, unit: str) -> date:
    unit = unit.lower().rstrip("s")
    if unit == "month":
        return _add_months(incident, amount)
    days = {"hour": math.ceil(amount / 24), "day": amount, "week": amount * 7}[unit]
    return incident + timedelta(days=days)


def deadline_verdict(
    amount: int, unit: str, incident: date | None, reported: date | None
) -> ConditionVerdict:
    if incident is None or reported is None or reported < incident:
        return ConditionVerdict.UNKNOWN
    deadline = _deadline_date(incident, amount, unit)
    return ConditionVerdict.SATISFIED if reported <= deadline else ConditionVerdict.NOT_SATISFIED


def evaluate_deadline(
    clause_text: str, incident: date | None, reported: date | None
) -> ConditionVerdict | None:
    """Fallback for clauses with no stored deadline: match 'within N days of the incident'."""
    match = _DEADLINE.search(clause_text)
    if match is None:
        return None
    return deadline_verdict(int(match[1]), match[2].lower().rstrip("s"), incident, reported)


def code_condition_verdicts(policy: Policy, claim: Claim) -> dict[str, ConditionVerdict]:
    verdicts: dict[str, ConditionVerdict] = {}
    for clause in policy.clauses:
        if clause.kind is not ClauseKind.CONDITION:
            continue
        if clause.deadline_amount and clause.deadline_unit:
            verdict: ConditionVerdict | None = deadline_verdict(
                clause.deadline_amount,
                clause.deadline_unit,
                claim.incident_date,
                claim.reported_date,
            )
        else:
            verdict = evaluate_deadline(clause.text, claim.incident_date, claim.reported_date)
        if verdict is not None:
            verdicts[clause.clause_id] = verdict
    return verdicts
