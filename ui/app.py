import os
from typing import Protocol

import streamlit as st

from ui.client import ApiClient, ServiceError


class UploadFile(Protocol):
    name: str

    def getvalue(self) -> bytes: ...


def _status_message(payload: dict[str, object]) -> str:
    return f"Extraction status: {payload.get('extraction_status', 'unknown')}"


def _remember(entity: str, payload: dict[str, object]) -> None:
    identifier_key = f"{entity}_id"
    identifier = payload.get(identifier_key)
    if not isinstance(identifier, str):
        st.error("The service response did not include a document identifier.")
        return
    collection = "policies" if entity == "policy" else "claims"
    records = st.session_state.setdefault(collection, {})
    records[identifier] = payload
    st.success(f"{entity.title()} ID: {identifier}")
    st.caption(_status_message(payload))
    details = {
        key: payload.get(key)
        for key in (
            "holder",
            "policy_number",
            "period_start",
            "period_end",
            "clauses",
            "claimant",
            "incident_date",
            "claimed_amount",
            "amount_source",
        )
        if payload.get(key) is not None
    }
    if details:
        st.json(details)
    if payload.get("model_status") == "model_unavailable":
        st.warning(
            "The document is stored; extraction will be retried when the model is available."
        )


def _submit_document(
    api: ApiClient, entity: str, pasted_text: str, uploaded_file: UploadFile | None
) -> None:
    try:
        if uploaded_file is not None:
            name = uploaded_file.name
            content = uploaded_file.getvalue()
            payload = api.upload_file(entity, name, content)
        else:
            payload = api.submit_text(entity, pasted_text)
        _remember(entity, payload)
    except ServiceError as error:
        st.error(error.message)


def _render_upload_tab(api: ApiClient, entity: str) -> None:
    st.radio(
        f"{entity.title()} input method",
        options=("Paste text", "Upload file"),
        key=f"{entity}_input_method",
        horizontal=True,
    )
    if st.session_state[f"{entity}_input_method"] == "Paste text":
        pasted_text = st.text_area(f"Paste {entity} text", key=f"{entity}_text")
        if st.button(f"Submit {entity}", key=f"submit_{entity}"):
            _submit_document(api, entity, pasted_text, None)
    else:
        uploaded_file = st.file_uploader(
            f"Choose {entity} file",
            type=["txt", "md", "docx", "pdf"],
            key=f"{entity}_file",
        )
        if st.button(f"Upload {entity}", key=f"upload_{entity}"):
            if uploaded_file is None:
                st.error("Choose a file first.")
            else:
                _submit_document(api, entity, "", uploaded_file)


def _select_known_id(entity: str) -> None:
    st.session_state[f"{entity}_id"] = st.session_state[f"known_{entity}_id"]


def _render_validation_tab(api: ApiClient) -> None:
    policies = st.session_state.setdefault("policies", {})
    claims = st.session_state.setdefault("claims", {})
    policy_options = ["", *policies.keys()]
    claim_options = ["", *claims.keys()]
    st.selectbox(
        "Created policy IDs",
        policy_options,
        key="known_policy_id",
        on_change=_select_known_id,
        args=("policy",),
    )
    st.selectbox(
        "Created claim IDs",
        claim_options,
        key="known_claim_id",
        on_change=_select_known_id,
        args=("claim",),
    )
    st.text_input("Policy ID", key="policy_id")
    st.text_input("Claim ID", key="claim_id")
    if st.button("Validate", key="validate"):
        try:
            result = api.validate(st.session_state["claim_id"], st.session_state["policy_id"])
        except ServiceError as error:
            st.error(error.message)
            return
        decision = str(result.get("decision", "UNCERTAIN"))
        st.markdown(f"### Decision: {decision}")
        confidence = result.get("confidence", 0)
        st.metric(
            "Confidence",
            confidence if isinstance(confidence, (int, float)) else "Unavailable",
        )
        if decision == "UNCERTAIN":
            st.warning("Human review required: this result is uncertain.")
        st.write("Applicable coverage", result.get("applicable_coverage", []))
        st.write("Applicable exclusions", result.get("applicable_exclusions", []))
        st.write("Deductible", result.get("deductible"))
        st.write("Notes", result.get("notes", ""))
        st.subheader("Evidence")
        evidence_items = result.get("evidence", [])
        if isinstance(evidence_items, list):
            for evidence in evidence_items:
                if isinstance(evidence, dict):
                    st.write(evidence.get("quote", ""))


def render() -> None:
    st.set_page_config(page_title="Claim Coverage Validator", layout="wide")
    st.title("Claim Coverage Validator")
    base_url = st.sidebar.text_input(
        "Service API URL", value=os.environ.get("CLAIM_API_URL", "http://localhost:8000")
    )
    api = ApiClient(base_url)
    policy_tab, claim_tab, validate_tab = st.tabs(["Policy", "Claim", "Validate"])
    with policy_tab:
        _render_upload_tab(api, "policy")
    with claim_tab:
        _render_upload_tab(api, "claim")
    with validate_tab:
        _render_validation_tab(api)


render()
