"""Builders for scripted model replies, shaped the way the DSPy JSON adapter expects them."""

import json

from tests.conftest import fixture_text
from tests.scripted_policy import scripted_extraction

ALL_CLAUSES = ["coverage", "deductible", "2.1", "2.2", "2.3", "3.1", "3.2"]
ALL_RESTRICTIONS = ["coverage", "2.1", "2.2", "2.3"]
ALL_CONDITIONS = ["3.1", "3.2"]


def policy_extraction_reply(
    holder: str | None = "Maria Alvarez",
    policy_number: str | None = "HP-2026-0042",
    period: str | None = "1 January 2026 to 31 December 2026",
    text: str | None = None,
) -> str:
    """A scripted model answer in the section format for the invented policy text."""
    extraction = scripted_extraction(fixture_text("policy_homeowner.md") if text is None else text)
    result = extraction.model_dump(mode="json")
    result["identification"] = {"policy_number": policy_number, "period": period}
    result["policyholder"] = {"name": holder}
    return json.dumps({"result": result})


def claim_extraction_reply(
    claimant: str | None = "Maria Alvarez",
    incident_date: str | None = "10 March 2026",
    reported_date: str | None = "12 March 2026",
    amount: str | None = "$4,200.00",
    narrative: str | None = None,
) -> str:
    return json.dumps(
        {
            "result": {
                "narrative": narrative,
                "identification": {"policy_holder": claimant},
                "incident": {"incident_date": incident_date, "reported_date": reported_date},
                "damage": {"estimated_damage": amount, "items": []},
            }
        }
    )


def selection_reply(clause_ids: list[str] | None = None) -> str:
    """A scripted clause selection; by default every clause the extraction path produces."""
    return json.dumps({"result": {"clause_ids": clause_ids or ALL_CLAUSES, "notes": ""}})


def with_selection(replies: list[str]) -> list[str]:
    """Prefix the decision replies with the clause selection the flow makes first."""
    return [selection_reply(), *replies]


def decision_reply(**overrides: object) -> str:
    result: dict[str, object] = {
        "decision": "COVERED",
        "coverage_clause_ids": ["coverage"],
        "restriction_verdicts": [
            {"clause_id": clause_id, "verdict": "does_not_apply"} for clause_id in ALL_RESTRICTIONS
        ],
        "condition_verdicts": [
            {"clause_id": clause_id, "verdict": "satisfied"} for clause_id in ALL_CONDITIONS
        ],
        "conflicts": [],
        "excluded_item_indexes": [],
        "deductible_clause_id": "deductible",
        "evidence": [
            {
                "clause_id": "coverage",
                "quote": "sudden and accidental discharge of water from a plumbing system",
            }
        ],
        "confidence": 0.9,
        "notes": "A burst pipe is a named peril and no exclusion applies.",
    }
    result.update(overrides)
    return json.dumps({"result": result})
