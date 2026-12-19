from claim_validator.schemas import (
    Decision,
    ElementStatus,
    ReasonerOutput,
    RestrictionEntry,
    RestrictionVerdict,
)


def _is_partial_match(entry: RestrictionEntry) -> bool:
    statuses = {check.status for check in entry.elements}
    if ElementStatus.UNCLEAR in statuses:
        return True
    return ElementStatus.MET in statuses and ElementStatus.NOT_MET in statuses


def apply_element_check(output: ReasonerOutput) -> ReasonerOutput:
    """A restriction ruled out while its wording is only partly matched becomes may_apply.

    The decision then becomes UNCERTAIN, so a person reviews it. Returns the same object when
    nothing changes.
    """
    forced = [
        entry.clause_id
        for entry in output.restriction_verdicts
        if entry.verdict is RestrictionVerdict.DOES_NOT_APPLY and _is_partial_match(entry)
    ]
    if not forced:
        return output
    verdicts = [
        entry.model_copy(update={"verdict": RestrictionVerdict.MAY_APPLY})
        if entry.clause_id in forced
        else entry
        for entry in output.restriction_verdicts
    ]
    note = (
        f"Restriction(s) {', '.join(forced)} were ruled out by the model, but the facts match "
        "only part of their wording, so they may apply."
    )
    return output.model_copy(
        update={
            "decision": Decision.UNCERTAIN,
            "restriction_verdicts": verdicts,
            "notes": f"{output.notes.strip()} {note}".strip(),
        }
    )
