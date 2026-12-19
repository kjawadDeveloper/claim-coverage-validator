from dataclasses import dataclass, field
from typing import Protocol

from claim_validator.models import SourceFormat


class DocumentError(Exception):
    """The submitted document cannot be turned into text (reported as invalid input)."""


class UnsupportedMediaTypeError(DocumentError):
    """No reader exists for the declared content type."""


@dataclass(frozen=True)
class ReadResult:
    text: str
    source_format: SourceFormat
    fields: dict[str, object] = field(default_factory=dict)


class DocumentReader(Protocol):
    def read(self, content: bytes) -> ReadResult: ...
