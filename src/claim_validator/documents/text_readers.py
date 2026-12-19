import json

from claim_validator.documents.base import DocumentError, ReadResult
from claim_validator.models import SourceFormat


def decode_utf8(content: bytes) -> str:
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError as error:
        raise DocumentError("The document is not valid UTF-8 text.") from error


class TextReader:
    """Plain text and Markdown are stored exactly as written; Markdown is never rendered."""

    def __init__(self, source_format: SourceFormat) -> None:
        self._source_format = source_format

    def read(self, content: bytes) -> ReadResult:
        return ReadResult(text=decode_utf8(content), source_format=self._source_format)


class JsonReader:
    def read(self, content: bytes) -> ReadResult:
        try:
            parsed = json.loads(decode_utf8(content))
        except json.JSONDecodeError as error:
            raise DocumentError("The request body is not valid JSON.") from error
        if not isinstance(parsed, dict) or not isinstance(parsed.get("text"), str):
            raise DocumentError('The JSON body must be an object with a string "text" field.')
        fields = {key: value for key, value in parsed.items() if key != "text"}
        return ReadResult(text=parsed["text"], source_format=SourceFormat.JSON, fields=fields)
