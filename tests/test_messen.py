from pathlib import Path

import pytest

from minus_eins.erkennen import ErkennungFehlgeschlagen
from minus_eins.messen import faelle_laden, messen
from minus_eins.modelle import Erkennung, Kategorie, Sicherheit, Verbrauch, Zustand

BEISPIEL = Path(__file__).parent.parent / "testset" / "beispiel.csv"


def antwort(gegenstand: str, kategorie: str, akku: bool = False) -> tuple[Erkennung, Verbrauch]:
    erkennung = Erkennung(
        gegenstand=gegenstand,
        kategorie=Kategorie(kategorie),
        zustand=Zustand.GEBRAUCHT,
        enthaelt_akku=akku,
        sicherheit=Sicherheit.HOCH,
    )
    return erkennung, Verbrauch(input_tokens=1000, output_tokens=100, millisekunden=800)


def test_beispieldatei_ist_lesbar():
    faelle = faelle_laden(BEISPIEL)
    assert len(faelle) == 5
    assert faelle[2].namen == ["Knopfzelle", "Batterie"]
    assert faelle[2].ist_gefahrgut


def test_bericht_zaehlt_treffer_fehler_und_gefahrgut():
    antworten = {
        "toaster.jpg": antwort("Alter Toaster", "elektrogeraet"),
        "fernbedienung.heic": antwort("Fernbedienung", "haushalt"),  # Gefahrgut übersehen
        "knopfzelle.jpg": antwort("Batterie", "akku_batterie", akku=True),
        "jeans.jpg": antwort("Decke", "textil"),  # Name falsch, aber harmlos
    }

    def erkenne(datei: str):
        if datei not in antworten:
            raise ErkennungFehlgeschlagen("keine Antwort")
        return antworten[datei]

    bericht = messen(faelle_laden(BEISPIEL), "modell", erkenne)

    assert bericht.richtig == 2
    assert [e.fall.datei for e in bericht.uebersehen] == ["fernbedienung.heic"]
    assert bericht.ergebnisse[4].fehler == "keine Antwort"
    assert bericht.kosten(preis_input=1.0, preis_output=10.0) == pytest.approx(0.008)
