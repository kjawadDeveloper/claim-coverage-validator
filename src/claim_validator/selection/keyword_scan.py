import re

_RESTRICTION_KEYWORDS = re.compile(
    r"\b(?:except|excluded|not covered|unless|provided that|subject to|does not apply)\b",
    re.IGNORECASE,
)
_SNIPPET_CHARS = 60


def matches_restriction_keywords(text: str) -> bool:
    return _RESTRICTION_KEYWORDS.search(text) is not None


def restriction_snippet(text: str) -> str | None:
    """The first restriction keyword with a little context, or None when there is none."""
    match = _RESTRICTION_KEYWORDS.search(text)
    if match is None:
        return None
    start = max(0, match.start() - _SNIPPET_CHARS // 2)
    return " ".join(text[start : match.end() + _SNIPPET_CHARS].split())
