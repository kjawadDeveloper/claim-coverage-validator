import re
from datetime import date

_MONTHS = {
    name: number
    for number, names in enumerate(
        [
            ("january", "jan"),
            ("february", "feb"),
            ("march", "mar"),
            ("april", "apr"),
            ("may",),
            ("june", "jun"),
            ("july", "jul"),
            ("august", "aug"),
            ("september", "sep", "sept"),
            ("october", "oct"),
            ("november", "nov"),
            ("december", "dec"),
        ],
        start=1,
    )
    for name in names
}
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_DAY_MONTH_YEAR = re.compile(r"^(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\.?,?\s+(\d{4})$")
_MONTH_DAY_YEAR = re.compile(r"^([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$")
_NUMERIC = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_PERIOD_SEPARATOR = re.compile(r"\s+(?:to|through|until|till|-|\u2013|\u2014)\s+", re.IGNORECASE)
_BETWEEN = re.compile(r"^between\s+(.+?)\s+and\s+(.+)$", re.IGNORECASE)


def _build(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_date(text: str) -> date | None:
    """Normalize a date; return None when the text is invalid or the day/month order is unclear."""
    value = text.strip().rstrip(".")
    if match := _ISO.match(value):
        return _build(int(match[1]), int(match[2]), int(match[3]))
    if match := _DAY_MONTH_YEAR.match(value):
        month = _MONTHS.get(match[2].lower())
        return None if month is None else _build(int(match[3]), month, int(match[1]))
    if match := _MONTH_DAY_YEAR.match(value):
        month = _MONTHS.get(match[1].lower())
        return None if month is None else _build(int(match[3]), month, int(match[2]))
    if match := _NUMERIC.match(value):
        first, second, year = int(match[1]), int(match[2]), int(match[3])
        if first > 12:
            return _build(year, second, first)
        if second > 12 or first == second:
            return _build(year, first, second)
    return None


def parse_period(text: str) -> tuple[date, date] | None:
    value = text.strip()
    if between := _BETWEEN.match(value):
        parts = [between[1], between[2]]
    else:
        value = re.sub(r"^from\s+", "", value, flags=re.IGNORECASE)
        parts = _PERIOD_SEPARATOR.split(value, maxsplit=1)
    if len(parts) != 2:
        return None
    start, end = parse_date(parts[0]), parse_date(parts[1])
    if start is None or end is None or start > end:
        return None
    return start, end
