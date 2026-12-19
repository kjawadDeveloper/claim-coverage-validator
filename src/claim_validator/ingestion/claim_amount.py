import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from claim_validator.models import AmountSource, ClaimItem

_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_ANY_FIGURE = re.compile(rf"(?:USD|EUR|GBP|[$€£])?\s*({_NUMBER})(\s*[kKmM]\b)?")
_CURRENCY_FIGURE = re.compile(rf"(?:USD|EUR|GBP|[$€£])\s*({_NUMBER})(\s*[kKmM]\b)?")
_LABEL = re.compile(
    r"^[ \t]*(?:estimated\s+damages?|claimed\s+amount|amount\s+claimed|total\s+damages?"
    r"|total\s+claimed|estimated\s+(?:loss|cost))\s*[:\-\u2013]\s*(.+?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_ITEM = re.compile(
    r"^[ \t]*Item\s*[-:\u2013]\s*(?P<desc>.+?)\s*[:\-\u2013]\s*"
    r"(?P<amount>(?:USD|EUR|GBP|[$€£]).*?)\s*$",
    re.MULTILINE,
)


@dataclass(frozen=True)
class AmountResult:
    amount: Decimal | None
    source: AmountSource


def _to_decimal(raw: str) -> Decimal | None:
    try:
        value = Decimal(raw.replace(",", ""))
    except InvalidOperation:
        return None
    return value if value.as_tuple().exponent >= -2 else None  # type: ignore[operator]


def parse_money(text: str) -> Decimal | None:
    """Normalize one money figure; anything ambiguous (several figures, k/m suffix) is None."""
    matches = _ANY_FIGURE.findall(text)
    if not matches or any(suffix for _, suffix in matches):
        return None
    values = {_to_decimal(number) for number, _ in matches}
    return values.pop() if len(values) == 1 else None


def single_currency_figure(text: str) -> AmountResult:
    matches = _CURRENCY_FIGURE.findall(text)
    if any(suffix for _, suffix in matches):
        return AmountResult(None, AmountSource.UNPARSEABLE)
    values = {_to_decimal(number) for number, _ in matches}
    if not values:
        return AmountResult(None, AmountSource.NOT_FOUND)
    if len(values) > 1 or None in values:
        return AmountResult(None, AmountSource.CONFLICTING_FIGURES)
    return AmountResult(values.pop(), AmountSource.SINGLE_FIGURE)


def determine_claimed_amount(text: str, submitted: Decimal | None) -> AmountResult:
    """Order: submitted amount, labelled field, single unambiguous currency figure."""
    if submitted is not None:
        return AmountResult(submitted, AmountSource.SUBMITTED)
    labelled = [parse_money(value) for value in _LABEL.findall(text)]
    if labelled:
        found = {value for value in labelled if value is not None}
        if not found:
            return AmountResult(None, AmountSource.UNPARSEABLE)
        if len(found) > 1:
            return AmountResult(None, AmountSource.CONFLICTING_FIGURES)
        return AmountResult(found.pop(), AmountSource.LABELLED_FIELD)
    return single_currency_figure(text)


def reconcile_extracted_amount(current: AmountResult, extracted_text: str | None) -> AmountResult:
    """Use a verified model-extracted amount to fill a gap, or flag a disagreement."""
    if current.source is AmountSource.SUBMITTED or not extracted_text:
        return current
    extracted = parse_money(extracted_text)
    if extracted is None:
        return current
    if current.amount is not None:
        if extracted == current.amount:
            return current
        return AmountResult(None, AmountSource.CONFLICTING_FIGURES)
    if current.source in (AmountSource.NOT_FOUND, AmountSource.UNPARSEABLE):
        return AmountResult(extracted, AmountSource.EXTRACTED)
    return current


def parse_items(text: str) -> list[ClaimItem]:
    items: list[ClaimItem] = []
    for match in _ITEM.finditer(text):
        items.append(
            ClaimItem(
                index=len(items),
                description=match["desc"],
                amount=parse_money(match["amount"]),
            )
        )
    return items
