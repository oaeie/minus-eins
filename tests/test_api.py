from pathlib import Path

from minus_eins.api import schema, schema_schreiben

APP_SCHEMA = Path(__file__).parent.parent / "app" / "src" / "api" / "schema.json"


def test_schema_enthaelt_alle_modelle():
    namen = set(schema()["$defs"])
    assert {"UploadZiel", "AnalyseAnfrage", "Analyse", "Entscheidung"} <= namen
    assert {"Erkennung", "Vorschlag", "Pruefergebnis", "Status"} <= namen


def test_schema_der_app_ist_aktuell(tmp_path):
    """Schlägt fehl, wenn ein Modell geändert wurde, ohne `minus-eins schema` laufen zu lassen."""
    neu = tmp_path / "schema.json"
    schema_schreiben(neu)
    assert APP_SCHEMA.read_text(encoding="utf-8") == neu.read_text(encoding="utf-8")
