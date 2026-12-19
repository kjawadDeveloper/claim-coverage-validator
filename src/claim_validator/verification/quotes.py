def _collapse(text: str) -> tuple[str, list[int]]:
    """Collapse whitespace runs to one space, remembering where each kept char came from."""
    chars: list[str] = []
    origins: list[int] = []
    in_space = False
    for index, char in enumerate(text):
        if char.isspace():
            if not in_space:
                chars.append(" ")
                origins.append(index)
            in_space = True
        else:
            chars.append(char)
            origins.append(index)
            in_space = False
    return "".join(chars), origins


def locate_span(text: str, value: str, start: int = 0) -> tuple[int, int] | None:
    """Find value in text at or after start, ignoring whitespace differences only.

    Returns the (start, end) offsets of the text's own slice, so callers can keep the original
    characters and check that matches come in order without overlapping.
    """
    wanted = " ".join(value.split())
    if not wanted:
        return None
    collapsed, origins = _collapse(text)
    first_allowed = next((i for i, origin in enumerate(origins) if origin >= start), len(origins))
    found = collapsed.find(wanted, first_allowed)
    if found < 0:
        return None
    last = found + len(wanted) - 1
    return origins[found], origins[last] + 1


def locate_verbatim(text: str, value: str) -> str | None:
    """Find value in text ignoring whitespace differences only; return the text's own slice."""
    span = locate_span(text, value)
    return None if span is None else text[span[0] : span[1]]
