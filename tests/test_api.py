import json
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from minus_eins.api import Analysis, AnalysisRequest, AnalysisState, schema, write_schema
from minus_eins.check import Status, check
from minus_eins.waste_guide import WasteEntry, lookup

APP_SCHEMA = Path(__file__).parent.parent / "app" / "src" / "api" / "schema.json"


def test_schema_contains_all_models():
    names = set(schema()["$defs"])
    assert {
        "UploadTarget",
        "AnalysisRequest",
        "AnalysisStarted",
        "AnalysisState",
        "Analysis",
        "ApiError",
        "Decision",
    } <= names
    assert {"Recognition", "Proposal", "CheckResult", "Status"} <= names


def test_app_schema_is_up_to_date(tmp_path):
    """Fails when a model changed without running `minus-eins schema`."""
    fresh = tmp_path / "schema.json"
    write_schema(fresh)
    assert APP_SCHEMA.read_text(encoding="utf-8") == fresh.read_text(encoding="utf-8")


APP_EXAMPLES = Path(__file__).parent.parent / "app" / "src" / "api" / "examples.json"


def test_app_examples_match_the_real_check():
    """The app is tested against these answers, so they must be what `check()` really returns."""
    guide = lookup(
        [
            WasteEntry(
                waste_type="Elektrokleingeräte", disposal="Wertstoffhof", as_of=date(2026, 12, 23)
            ),
            WasteEntry(waste_type="Glühlampen", disposal="Restmülltonne", as_of=date(2026, 12, 23)),
        ]
    )
    examples = json.loads(APP_EXAMPLES.read_text(encoding="utf-8"))
    assert {e["check"]["status"] for e in examples} == {s.value for s in Status}
    for example in examples:
        analysis = Analysis.model_validate(example)
        assert check(analysis.recognition, analysis.proposal, guide) == analysis.check, analysis.id


def test_client_sends_only_ids_or_text_never_a_key():
    """The server makes the ids, so no client can point at another user's photo."""
    assert set(AnalysisRequest.model_fields) == {"upload_id", "description"}


@pytest.mark.parametrize(
    "body",
    [{}, {"upload_id": "u", "description": "alter Toaster"}, {"description": " x "}],
)
def test_analysis_request_needs_exactly_one_input(body):
    with pytest.raises(ValidationError):
        AnalysisRequest.model_validate(body)


def test_analysis_request_takes_a_description_instead_of_a_photo():
    request = AnalysisRequest.model_validate({"description": "  alter Toaster  "})
    assert request.description == "alter Toaster"
    assert request.upload_id is None


def example_analysis() -> dict:
    return json.loads(APP_EXAMPLES.read_text(encoding="utf-8"))[0]


@pytest.mark.parametrize(
    "state",
    [
        {"id": "a", "status": "pending"},
        {"id": "a", "status": "done", "analysis": "EXAMPLE"},
        {"id": "a", "status": "failed", "error": {"code": "Throttling", "retryable": True}},
    ],
)
def test_valid_analysis_states(state):
    if state.get("analysis") == "EXAMPLE":
        state = state | {"analysis": example_analysis()}
    AnalysisState.model_validate(state)


@pytest.mark.parametrize(
    "state",
    [
        {"id": "a", "status": "done"},  # done without a result
        {"id": "a", "status": "pending", "error": {"code": "x", "retryable": False}},
        {"id": "a", "status": "failed"},  # failed without a reason
        {"id": "a", "status": "pending", "retry_after_ms": 0},  # would poll in a tight loop
    ],
)
def test_inconsistent_analysis_states_are_refused(state):
    with pytest.raises(ValidationError):
        AnalysisState.model_validate(state)
