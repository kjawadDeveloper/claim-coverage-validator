import json

import pytest

from claim_validator.documents import DocumentError, UnsupportedMediaTypeError, read_document
from claim_validator.models import SourceFormat


def test_plain_text_is_decoded_unchanged() -> None:
    result = read_document("text/plain", b"Line one.\n\n  Line  two.\n")

    assert result.text == "Line one.\n\n  Line  two.\n"
    assert result.source_format is SourceFormat.PLAIN


def test_markdown_is_stored_as_written_not_rendered() -> None:
    result = read_document("text/markdown; charset=utf-8", b"# Title\n\n- item")

    assert result.text == "# Title\n\n- item"
    assert result.source_format is SourceFormat.MARKDOWN


def test_json_text_field_is_extracted_with_the_other_fields() -> None:
    body = json.dumps({"text": "Policy text", "name": "Home", "claimed_amount": "10.00"}).encode()

    result = read_document("application/json", body)

    assert result.text == "Policy text"
    assert result.source_format is SourceFormat.JSON
    assert result.fields == {"name": "Home", "claimed_amount": "10.00"}


@pytest.mark.parametrize("body", [b"not json", b"[1]", b'{"text": 5}', b'{"other": "x"}'])
def test_bad_json_is_an_input_error(body: bytes) -> None:
    with pytest.raises(DocumentError):
        read_document("application/json", body)


def test_bytes_that_are_not_utf8_are_an_input_error() -> None:
    with pytest.raises(DocumentError):
        read_document("text/plain", b"\xff\xfe\x00bad")


def test_unknown_content_types_are_unsupported() -> None:
    with pytest.raises(UnsupportedMediaTypeError):
        read_document("image/png", b"x")
    with pytest.raises(UnsupportedMediaTypeError):
        read_document(None, b"x")
