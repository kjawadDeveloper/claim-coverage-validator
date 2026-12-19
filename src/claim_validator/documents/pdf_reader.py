import io

from pypdf import PdfReader

from claim_validator.documents.base import DocumentError, ReadResult
from claim_validator.models import SourceFormat

MAX_PDF_PAGES = 300


class PdfDocumentReader:
    """Extracts text only. Scanned, encrypted or unreadable PDFs are input errors, not crashes."""

    def read(self, content: bytes) -> ReadResult:
        if not content.startswith(b"%PDF-"):
            raise DocumentError("The file does not look like a PDF.")
        try:
            reader = PdfReader(io.BytesIO(content))
            if reader.is_encrypted:
                raise DocumentError("The PDF is encrypted and cannot be read.")
            if len(reader.pages) > MAX_PDF_PAGES:
                raise DocumentError(f"The PDF has more than {MAX_PDF_PAGES} pages.")
            pages = [page.extract_text() or "" for page in reader.pages]
        except DocumentError:
            raise
        except Exception as error:
            raise DocumentError("The PDF could not be read.") from error
        text = "\n".join(pages).replace("\x0c", "\n")
        if not text.strip():
            raise DocumentError("The PDF has no text (scanned documents are not supported).")
        return ReadResult(text=text, source_format=SourceFormat.PDF)
