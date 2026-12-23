from pathlib import Path

from minus_eins.api import schema, write_schema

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
