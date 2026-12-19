import claim_validator.safety.delimiter as module
from claim_validator.safety.delimiter import data_block, new_delimiter


def test_each_call_draws_a_different_token() -> None:
    assert new_delimiter(["a"]) != new_delimiter(["a"])


def test_a_token_that_occurs_in_the_texts_is_redrawn(monkeypatch: object) -> None:

    tokens = iter(["aaaa", "bbbb"])
    monkeypatch.setattr(module.secrets, "token_hex", lambda _n: next(tokens))  # type: ignore[attr-defined]

    assert new_delimiter(["text that contains aaaa inside"]) == "bbbb"


def test_data_block_wraps_text_without_changing_it() -> None:
    block = data_block("claim", "line1\nline2", "tok")

    assert block == "<<DATA-tok claim>>\nline1\nline2\n<</DATA-tok>>"
