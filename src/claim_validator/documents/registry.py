from claim_validator.documents.base import DocumentReader, ReadResult, UnsupportedMediaTypeError
from claim_validator.documents.docx_reader import DocxReader
from claim_validator.documents.pdf_reader import PdfDocumentReader
from claim_validator.documents.text_readers import JsonReader, TextReader
from claim_validator.models import SourceFormat

READERS: dict[str, DocumentReader] = {
    "application/json": JsonReader(),
    "text/plain": TextReader(SourceFormat.PLAIN),
    "text/markdown": TextReader(SourceFormat.MARKDOWN),
    "application/pdf": PdfDocumentReader(),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": DocxReader(),
}


def media_type(content_type: str | None) -> str:
    return (content_type or "").split(";")[0].strip().lower()


def read_document(content_type: str | None, content: bytes) -> ReadResult:
    reader = READERS.get(media_type(content_type))
    if reader is None:
        raise UnsupportedMediaTypeError(f"Unsupported content type: {content_type!r}.")
    return reader.read(content)
