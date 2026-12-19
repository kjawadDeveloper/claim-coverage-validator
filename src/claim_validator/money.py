import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from claim_validator.ingestion.claim_amount import single_currency_figure
from claim_validator.models import AmountSource, ClaimItem, Clause


@dataclass(frozen=True)
class CoveredFigures:
    deductible: Decimal | None
    payable: Decimal | None


def clause_amount(clause: Clause) -> Decimal | None:
    """The one currency figure a clause states (a limit or a deductible), else None."""
    result = single_currency_figure(clause.text)
    return result.amount if result.source is AmountSource.SINGLE_FIGURE else None


def covered_figures(claimed: Decimal | None, deductible_clause: Clause | None) -> CoveredFigures:
    deductible = None if deductible_clause is None else clause_amount(deductible_clause)
    if deductible is None or claimed is None:
        return CoveredFigures(deductible, None)
    return CoveredFigures(deductible, max(Decimal(0), claimed - deductible))


_PERCENT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")
_CENT = Decimal("0.01")


@dataclass(frozen=True)
class Split:
    covered: Decimal
    excluded: Decimal


def clause_percentage(clause: Clause) -> Decimal | None:
    """The one percentage a clause states, as a fraction between 0 and 1, else None."""
    found = set(_PERCENT.findall(clause.text))
    if len(found) != 1:
        return None
    percent = Decimal(found.pop())
    return percent / 100 if 0 < percent <= 100 else None


def excluded_items_total(items: Sequence[ClaimItem], indexes: Sequence[int]) -> Decimal | None:
    """Total of the named items, or None when one does not exist or has no amount."""
    by_index = {item.index: item for item in items}
    total = Decimal(0)
    for index in set(indexes):
        item = by_index.get(index)
        if item is None or item.amount is None:
            return None
        total += item.amount
    return total


def split_claim(
    claimed: Decimal,
    excluded_items: Decimal,
    limit: Decimal | None,
    proportion: Decimal | None,
) -> Split:
    """Excluded items come off first, then the covered share, then the limit caps the payout."""
    covered = max(Decimal(0), claimed - excluded_items)
    if proportion is not None:
        covered = (covered * proportion).quantize(_CENT, rounding=ROUND_HALF_UP)
    if limit is not None:
        covered = min(covered, limit)
    covered = min(covered, claimed)
    return Split(covered=covered, excluded=claimed - covered)
