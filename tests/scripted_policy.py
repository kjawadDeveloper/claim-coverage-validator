"""A scripted stand-in for the clauses a competent model would extract, used only by tests.

The product code never splits a policy; the model does. Tests that need plausible clauses for an
invented policy use this double. It is deliberately simple and is not part of the shipped code, so
it cannot hide a gap in the real pipeline.
"""

import re
from dataclasses import dataclass

from claim_validator.models import Clause, ClauseKind
from claim_validator.schemas import (
    ExtractedClause,
    FinancialTerms,
    PolicyExtraction,
    SpecialCondition,
)
from claim_validator.selection.keyword_scan import matches_restriction_keywords

_HEADING = re.compile(r"^(?:#{1,6}\s+(?P<markdown>.+?)|(?P<plain>Section\s+\d+\b.*?))\s*$")
_CLAUSE_START = re.compile(r"^(?P<id>\d+(?:\.\d+)+)[.)]?\s+\S")


@dataclass
class _Line:
    start: int
    end: int
    content: str


def _lines(text: str) -> list[_Line]:
    result: list[_Line] = []
    offset = 0
    for raw in text.splitlines(keepends=True):
        content = raw.rstrip("\r\n")
        result.append(_Line(offset, offset + len(content), content))
        offset += len(raw)
    return result


def _heading_title(content: str) -> str | None:
    match = _HEADING.match(content.strip())
    if match is None:
        return None
    return (match["markdown"] or match["plain"]).strip()


def _unique(clause_id: str, seen: dict[str, int]) -> str:
    seen[clause_id] = seen.get(clause_id, 0) + 1
    return clause_id if seen[clause_id] == 1 else f"{clause_id}#{seen[clause_id]}"


def _make_clause(clause_id: str, section: str, text: str) -> Clause:
    return Clause(
        clause_id=clause_id,
        label=clause_id if _CLAUSE_START.match(text.strip()) else None,
        section=section,
        kind=_kind(section, text),
        keyword_flag=matches_restriction_keywords(text),
        text=text,
    )


def _numbered_clauses(text: str, lines: list[_Line]) -> list[Clause]:
    clauses: list[Clause] = []
    seen: dict[str, int] = {}
    section = ""
    open_id: str | None = None
    open_start = 0
    open_end = 0
    previous_blank = True

    def close() -> None:
        nonlocal open_id
        if open_id is not None:
            clauses.append(_make_clause(open_id, section, text[open_start:open_end]))
            open_id = None

    for line in lines:
        stripped = line.content.strip()
        if not stripped:
            previous_blank = True
            continue
        title = _heading_title(line.content)
        start = _CLAUSE_START.match(stripped)
        if title is not None:
            close()
            section = title
        elif start is not None:
            close()
            open_id = _unique(start["id"], seen)
            open_start, open_end = line.start, line.end
        elif open_id is not None and not previous_blank:
            open_end = line.end
        else:
            close()
        previous_blank = False
    close()
    return clauses


def _paragraph_clauses(text: str, lines: list[_Line]) -> list[Clause]:
    clauses: list[Clause] = []
    section = ""
    section_number = 0
    clause_number = 0
    numbered_this_section = False
    block: list[_Line] = []

    def flush() -> None:
        nonlocal section_number, clause_number, numbered_this_section, block
        if not block:
            return
        if not numbered_this_section:
            section_number += 1
            clause_number = 0
            numbered_this_section = True
        clause_number += 1
        clauses.append(
            _make_clause(
                f"S{section_number}.C{clause_number}", section, text[block[0].start : block[-1].end]
            )
        )
        block = []

    for line in lines:
        if not line.content.strip():
            flush()
            continue
        title = _heading_title(line.content)
        if title is not None:
            flush()
            section = title
            numbered_this_section = False
        else:
            block.append(line)
    flush()
    return clauses


def _kind(section: str, clause_text: str) -> ClauseKind:
    """Classify from the section heading; clause text only splits limits from deductibles."""
    heading = section.lower()
    if "exclusion" in heading:
        return ClauseKind.EXCLUSION
    if "condition" in heading:
        return ClauseKind.CONDITION
    if "endorsement" in heading or "rider" in heading:
        return ClauseKind.ENDORSEMENT
    if "deductible" in heading or "limit" in heading:
        return ClauseKind.DEDUCTIBLE if "deductible" in clause_text.lower() else ClauseKind.LIMIT
    if "definition" in heading:
        return ClauseKind.DEFINITION
    if "cover" in heading:
        return ClauseKind.COVERAGE
    return ClauseKind.OTHER


def scripted_clauses(text: str) -> list[Clause]:
    """Clauses the way a competent model would return them for the invented fixtures."""
    lines = _lines(text)
    if any(_CLAUSE_START.match(line.content.strip()) for line in lines):
        clauses = _numbered_clauses(text, lines)
    elif any(_heading_title(line.content) is not None for line in lines):
        clauses = _paragraph_clauses(text, lines)
    else:
        clauses = []
    if clauses:
        return clauses
    return [Clause(clause_id="C1", kind=ClauseKind.OTHER, text=text.strip())]


def scripted_extraction(text: str) -> PolicyExtraction:
    """A model answer in the section format for the invented fixtures."""
    clauses = scripted_clauses(text)
    coverage = [c for c in clauses if c.kind is ClauseKind.COVERAGE]
    deductible = next((c for c in clauses if c.kind is ClauseKind.DEDUCTIBLE), None)
    block = None
    if coverage:
        first, last = coverage[0], coverage[-1]
        block = text[text.index(first.text) : text.rindex(last.text) + len(last.text)]
    return PolicyExtraction(
        financial_terms=FinancialTerms(deductible=deductible.text if deductible else None),
        coverage=block,
        exclusions=[
            ExtractedClause(clause_id=c.clause_id, text=c.text)
            for c in clauses
            if c.kind is ClauseKind.EXCLUSION
        ],
        special_conditions=[
            SpecialCondition(clause_id=c.clause_id, text=c.text)
            for c in clauses
            if c.kind is ClauseKind.CONDITION
        ],
    )
