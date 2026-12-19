import importlib
from pathlib import Path
from typing import Any

import pytest

streamlit = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

ROOT = Path(__file__).parents[2]
APP = ROOT / "ui/app.py"


class FakeApiClient:
    decision = "COVERED"
    error_message: str | None = None

    def __init__(self, _base_url: str) -> None:
        pass

    def submit_text(self, entity: str, text: str) -> dict[str, Any]:
        if self.error_message:
            raise self._error()
        identifier = "pol_test" if entity == "policy" else "clm_test"
        return {
            f"{entity}_id": identifier,
            "extraction_status": "ready",
            "holder": "Example Holder",
            "policy_number": "POL-TEST",
            "clauses": [],
            "claimant": "Example Claimant",
            "incident_date": "2026-03-10",
            "claimed_amount": "25.00",
            "amount_source": "labelled_field",
        }

    def upload_file(self, entity: str, filename: str, content: bytes) -> dict[str, Any]:
        return self.submit_text(entity, f"{filename}:{len(content)}")

    def validate(self, claim_id: str, policy_id: str) -> dict[str, Any]:
        if self.error_message:
            raise self._error()
        return {
            "decision": self.decision,
            "applicable_coverage": [],
            "applicable_exclusions": [],
            "deductible": None,
            "confidence": 0.4,
            "evidence": [],
            "notes": "Review these invented sample details.",
        }

    def _error(self) -> Exception:
        module = importlib.import_module("ui.client")
        return module.ServiceError(503, "model_unavailable", self.error_message or "Service error")


def patch_client(monkeypatch: pytest.MonkeyPatch) -> None:
    assert APP.is_file(), "UI app is not implemented"
    module = importlib.import_module("ui.client")
    monkeypatch.setattr(module, "ApiClient", FakeApiClient)


def test_page_has_three_tabs_and_no_data_clearing_control(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_client(monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=10)

    assert [tab.label for tab in app.tabs] == ["Policy", "Claim", "Validate"]
    assert not any("clear" in button.label.lower() for button in app.button)


def test_pasting_policy_shows_identifier_and_extraction_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patch_client(monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=10)
    app.text_area(key="policy_text").set_value("Invented policy text").run(timeout=10)
    app.button(key="submit_policy").click().run(timeout=10)

    assert any("pol_test" in element.value for element in app.success)
    assert any("ready" in element.value for element in app.caption)


def test_submitted_policy_appears_in_validate_dropdown(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_client(monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=10)
    app.text_area(key="policy_text").set_value("Invented policy text").run(timeout=10)
    app.button(key="submit_policy").click().run(timeout=10)

    assert "pol_test" in app.selectbox(key="known_policy_id").options


def test_validate_uses_selected_claim_and_policy_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_client(monkeypatch)
    submitted_ids: list[tuple[str, str]] = []
    original_validate = FakeApiClient.validate

    def record_validate(self: FakeApiClient, claim_id: str, policy_id: str) -> dict[str, Any]:
        submitted_ids.append((claim_id, policy_id))
        return original_validate(self, claim_id, policy_id)

    monkeypatch.setattr(FakeApiClient, "validate", record_validate)
    app = AppTest.from_file(str(APP)).run(timeout=10)
    app.text_area(key="policy_text").set_value("Invented policy text").run(timeout=10)
    app.button(key="submit_policy").click().run(timeout=10)
    app.text_area(key="claim_text").set_value("Invented claim text").run(timeout=10)
    app.button(key="submit_claim").click().run(timeout=10)

    app.selectbox(key="known_policy_id").select("pol_test").run(timeout=10)
    app.selectbox(key="known_claim_id").select("clm_test").run(timeout=10)
    app.button(key="validate").click().run(timeout=10)

    assert submitted_ids == [("clm_test", "pol_test")]
    assert app.text_input(key="policy_id").value == "pol_test"
    assert app.text_input(key="claim_id").value == "clm_test"

    app.text_input(key="policy_id").set_value("pol_manual")
    app.text_input(key="claim_id").set_value("clm_manual")
    app.button(key="validate").click().run(timeout=10)
    assert submitted_ids[-1] == ("clm_manual", "pol_manual")

    app.session_state["policies"]["pol_other"] = {}
    app.session_state["claims"]["clm_other"] = {}
    app.run(timeout=10)
    app.selectbox(key="known_policy_id").select("pol_other").run(timeout=10)
    app.selectbox(key="known_claim_id").select("clm_other").run(timeout=10)
    app.button(key="validate").click().run(timeout=10)
    assert submitted_ids[-1] == ("clm_other", "pol_other")


def test_validate_tab_displays_all_decision_classes_and_uncertain_review_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patch_client(monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=10)
    app.text_input(key="claim_id").set_value("clm_test")
    app.text_input(key="policy_id").set_value("pol_test")

    for decision in ("COVERED", "NOT_COVERED", "PARTIAL", "UNCERTAIN"):
        FakeApiClient.decision = decision
        app.button(key="validate").click().run(timeout=10)
        assert any(decision in element.value for element in app.markdown)
        if decision == "UNCERTAIN":
            assert any("human review" in element.value.lower() for element in app.warning)


def test_service_errors_are_shown_to_the_user(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_client(monkeypatch)
    FakeApiClient.error_message = "The selected model provider is unavailable."
    app = AppTest.from_file(str(APP)).run(timeout=10)
    app.text_area(key="policy_text").set_value("Invented policy text").run(timeout=10)
    app.button(key="submit_policy").click().run(timeout=10)

    assert any("provider is unavailable" in element.value.lower() for element in app.error)
    FakeApiClient.error_message = None
