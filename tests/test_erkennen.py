"""Alle Tests laufen ohne AWS: `FakeClient` ersetzt Bedrock."""

import pytest

from minus_eins.erkennen import SCHEMA, ErkennungFehlgeschlagen, erkennen
from minus_eins.modelle import Erkennung, Kategorie

TOASTER = {
    "gegenstand": "Toaster",
    "kategorie": "elektrogeraet",
    "zustand": "gebraucht",
    "enthaelt_akku": False,
    "sicherheit": "hoch",
}


class FakeClient:
    """Gibt vorbereitete Antworten der Reihe nach zurück und merkt sich die Aufrufe."""

    def __init__(self, *inhalte: list[dict]):
        self.inhalte = list(inhalte)
        self.aufrufe: list[dict] = []

    def converse(self, **kwargs) -> dict:
        self.aufrufe.append(kwargs)
        return {
            "output": {"message": {"role": "assistant", "content": self.inhalte.pop(0)}},
            "usage": {"inputTokens": 100, "outputTokens": 20},
            "metrics": {"latencyMs": 500},
        }


def tool(eingabe: dict) -> list[dict]:
    return [{"toolUse": {"toolUseId": "1", "name": "gegenstand_melden", "input": eingabe}}]


def test_gueltige_antwort():
    client = FakeClient(tool(TOASTER))
    erkennung, verbrauch = erkennen(client, "modell", b"jpeg")
    assert erkennung.gegenstand == "Toaster"
    assert erkennung.kategorie == Kategorie.ELEKTROGERAET
    assert verbrauch.input_tokens == 100
    assert len(client.aufrufe) == 1


def test_ungueltige_antwort_wird_einmal_wiederholt():
    client = FakeClient(tool(TOASTER | {"kategorie": "toaster"}), tool(TOASTER))
    _, verbrauch = erkennen(client, "modell", b"jpeg")
    assert verbrauch.input_tokens == 200  # beide Aufrufe kosten
    zweite_frage = client.aufrufe[1]["messages"][0]["content"][1]["text"]
    assert "ungültig" in zweite_frage


def test_nach_zwei_versuchen_ist_schluss():
    client = FakeClient([{"text": "Ein Toaster."}], [{"text": "Immer noch ein Toaster."}])
    with pytest.raises(ErkennungFehlgeschlagen):
        erkennen(client, "modell", b"jpeg")
    assert len(client.aufrufe) == 2


def test_schema_nutzt_oben_nur_was_nova_erlaubt():
    assert set(SCHEMA) == {"type", "properties", "required"}


def test_schema_passt_zum_datenmodell():
    assert set(SCHEMA["properties"]) == set(Erkennung.model_fields)
    assert set(SCHEMA["required"]) == set(Erkennung.model_fields)


def test_spielzeug_mit_akku_ist_gefahrgut():
    auto = Erkennung.model_validate(TOASTER | {"kategorie": "spielzeug", "enthaelt_akku": True})
    assert auto.ist_gefahrgut
