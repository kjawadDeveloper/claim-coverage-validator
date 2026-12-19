import io
import zipfile

import pytest

from claim_validator.documents import DocumentError, read_document
from claim_validator.documents.docx_reader import MAX_DOCX_XML_BYTES
from claim_validator.models import SourceFormat
from tests.documents import (
    make_blank_pdf,
    make_docx,
    make_encrypted_pdf,
    make_pdf,
)

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def test_docx_paragraphs_and_tables_become_plain_text() -> None:
    content = make_docx(
        ["1.1 We cover fire.", "2.1 We do not cover flood & mold."],
        tables=[[["Limit", "$10,000"], ["Deductible", "$500"]]],
    )

    result = read_document(DOCX, content)

    assert result.source_format is SourceFormat.DOCX
    assert result.text == (
        "1.1 We cover fire.\n2.1 We do not cover flood & mold.\nLimit\t$10,000\nDeductible\t$500"
    )


@pytest.mark.parametrize(
    "xml",
    [
        '<!DOCTYPE w [<!ENTITY x "boom">]><w:document xmlns:w="urn:x"><w:body/></w:document>',
        '<?xml version="1.0"?><!DOCTYPE foo><w:document xmlns:w="urn:x"/>',
    ],
)
def test_docx_with_a_doctype_or_entities_is_rejected(xml: str) -> None:
    with pytest.raises(DocumentError, match="DOCTYPE"):
        read_document(DOCX, make_docx(raw_document_xml=xml))


def test_a_docx_whose_xml_is_too_large_is_rejected() -> None:
    huge = '<w:document xmlns:w="urn:x"><w:body>' + "<w:p/>" * (MAX_DOCX_XML_BYTES // 6 + 10)
    huge += "</w:body></w:document>"

    with pytest.raises(DocumentError, match="too large"):
        read_document(DOCX, make_docx(raw_document_xml=huge))


def test_docx_must_be_a_zip_with_a_document_part() -> None:
    with pytest.raises(DocumentError):
        read_document(DOCX, b"plain text pretending to be a docx")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("other.txt", "x")
    with pytest.raises(DocumentError, match=r"word/document\.xml"):
        read_document(DOCX, buffer.getvalue())


def test_pdf_text_is_extracted() -> None:
    content = make_pdf(["1.1 We cover fire.", "2.1 We do not cover flood."])

    result = read_document("application/pdf", content)

    assert result.source_format is SourceFormat.PDF
    assert "1.1 We cover fire." in result.text
    assert "2.1 We do not cover flood." in result.text
    assert "\x0c" not in result.text


def test_pdf_without_text_encrypted_or_broken_is_an_input_error() -> None:
    for content, reason in [
        (make_blank_pdf(), "no text"),
        (make_encrypted_pdf(), "encrypted"),
        (b"%PDF-1.4 this is not really a pdf", "could not be read"),
    ]:
        with pytest.raises(DocumentError, match=reason):
            read_document("application/pdf", content)


@pytest.mark.parametrize(
    ("content_type", "content"),
    [("application/pdf", b"just text"), (DOCX, b"%PDF-1.4 actually a pdf")],
)
def test_content_that_does_not_match_the_declared_type_is_rejected(
    content_type: str, content: bytes
) -> None:
    with pytest.raises(DocumentError, match="does not look like"):
        read_document(content_type, content)
