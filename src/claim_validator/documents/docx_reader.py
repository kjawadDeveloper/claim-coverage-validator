import io
import zipfile
from xml.etree import ElementTree

from claim_validator.documents.base import DocumentError, ReadResult
from claim_validator.models import SourceFormat

MAX_DOCX_XML_BYTES = 10 * 1024 * 1024
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _paragraph_text(paragraph: ElementTree.Element) -> str:
    parts: list[str] = []
    for node in paragraph.iter():
        if node.tag == f"{_W}t":
            parts.append(node.text or "")
        elif node.tag == f"{_W}tab":
            parts.append("\t")
        elif node.tag == f"{_W}br":
            parts.append("\n")
    return "".join(parts)


def _table_lines(table: ElementTree.Element) -> list[str]:
    lines: list[str] = []
    for row in table.findall(f"{_W}tr"):
        cells = [
            " ".join(_paragraph_text(p) for p in cell.findall(f"{_W}p"))
            for cell in row.findall(f"{_W}tc")
        ]
        lines.append("\t".join(cells))
    return lines


class DocxReader:
    """Reads word/document.xml with the standard library; no external entities are ever resolved."""

    def read(self, content: bytes) -> ReadResult:
        xml = self._document_xml(content)
        if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
            raise DocumentError("The .docx contains a DOCTYPE or entity declaration.")
        try:
            root = ElementTree.fromstring(xml)
        except ElementTree.ParseError as error:
            raise DocumentError("The .docx document XML is not valid.") from error
        body = root.find(f"{_W}body")
        lines: list[str] = []
        for child in list(body) if body is not None else []:
            if child.tag == f"{_W}p":
                lines.append(_paragraph_text(child))
            elif child.tag == f"{_W}tbl":
                lines.extend(_table_lines(child))
        return ReadResult(text="\n".join(lines), source_format=SourceFormat.DOCX)

    def _document_xml(self, content: bytes) -> bytes:
        if not content.startswith(b"PK"):
            raise DocumentError("The file does not look like a .docx document.")
        try:
            archive = zipfile.ZipFile(io.BytesIO(content))
        except zipfile.BadZipFile as error:
            raise DocumentError("The file does not look like a .docx document.") from error
        try:
            info = archive.getinfo("word/document.xml")
        except KeyError as error:
            raise DocumentError("The .docx has no word/document.xml part.") from error
        if info.file_size > MAX_DOCX_XML_BYTES:
            raise DocumentError("The .docx document is too large.")
        with archive.open(info) as part:
            data = part.read(MAX_DOCX_XML_BYTES + 1)
        if len(data) > MAX_DOCX_XML_BYTES:
            raise DocumentError("The .docx document is too large.")
        return data
