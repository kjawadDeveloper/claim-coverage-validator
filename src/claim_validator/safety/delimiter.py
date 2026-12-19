import secrets
from collections.abc import Iterable


def new_delimiter(texts: Iterable[str]) -> str:
    """Draw a per-request token that does not occur in any of the texts it will fence."""
    blocks = list(texts)
    while True:
        token = secrets.token_hex(8)
        if not any(token in text for text in blocks):
            return token


def data_block(label: str, text: str, token: str) -> str:
    return f"<<DATA-{token} {label}>>\n{text}\n<</DATA-{token}>>"
