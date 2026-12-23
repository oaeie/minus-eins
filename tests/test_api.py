import json
from datetime import date
from pathlib import Path

from minus_eins.api import Analysis, schema, write_schema
from minus_eins.check import Status, check
from minus_eins.waste_guide import WasteEntry, lookup

APP_SCHEMA = Path(__file__).parent.parent / "app" / "src" / "api" / "schema.json"


def test_schema_contains_all_models():
    names = set(schema()["$defs"])
    assert {"UploadTarget", "AnalysisRequest", "Analysis", "Decision"} <= names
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
            )
        ]
    )
    examples = json.loads(APP_EXAMPLES.read_text(encoding="utf-8"))
    assert {e["check"]["status"] for e in examples} == {s.value for s in Status}
    for example in examples:
        analysis = Analysis.model_validate(example)
        assert check(analysis.recognition, analysis.proposal, guide) == analysis.check, analysis.id
