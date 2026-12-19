import re
from collections import Counter
from enum import Enum

_HONORIFICS = frozenset({"mr", "mrs", "ms", "miss", "mx", "dr", "prof", "sir", "madam"})
_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv"})
_COMPANY_WORDS = frozenset(
    {
        "ltd",
        "limited",
        "llc",
        "llp",
        "lp",
        "inc",
        "incorporated",
        "corp",
        "corporation",
        "co",
        "company",
        "gmbh",
        "plc",
        "pty",
        "sa",
        "ag",
        "holdings",
        "group",
    }
)
_NON_WORD = re.compile(r"\W+", re.UNICODE)


class NameMatch(Enum):
    MATCH = "match"
    MISMATCH = "mismatch"
    UNCLEAR = "unclear"


def _tokens(name: str | None) -> list[str]:
    if name is None:
        return []
    words = _NON_WORD.split(name.casefold())
    return [w for w in words if w and w not in _HONORIFICS and w not in _SUFFIXES]


def match_names(holder: str | None, claimant: str | None) -> NameMatch:
    """Same words in any order match; nothing in common is a clear mismatch; the rest is unclear."""
    holder_tokens, claimant_tokens = _tokens(holder), _tokens(claimant)
    if not holder_tokens or not claimant_tokens:
        return NameMatch.UNCLEAR
    if Counter(holder_tokens) == Counter(claimant_tokens):
        return NameMatch.MATCH
    if _COMPANY_WORDS & (set(holder_tokens) | set(claimant_tokens)):
        return NameMatch.UNCLEAR
    if not set(holder_tokens) & set(claimant_tokens):
        return NameMatch.MISMATCH
    return NameMatch.UNCLEAR
