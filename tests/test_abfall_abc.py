import csv
from datetime import date

from minus_eins.abfall_abc import Eintrag, csv_schreiben, eintraege_lesen, laden

# Erfundene Einträge im Aufbau der echten Seite. Kein Inhalt der Stadt im Repo.
SEITE = """
<html><body>
<nav><ul><li>Menü</li></ul></nav>
<div class="text-columns"><div class="w-full">
  <div class="mb-7-em"><div class="gd-title"><h2 class="block font-bold h2"></h2></div></div>
  <div class="grid md:grid-cols-2 gap-4-em">
    <div class="wysiwyg"><p>Testabfall, auch klein</p> </div>
    <div class="wysiwyg"><p>Wertstoffhof,<br>Fachhandel</p></div>
  </div>
</div></div>
<div class="text-columns"><div class="w-full">
  <div class="grid md:grid-cols-2 gap-4-em">
    <div class="wysiwyg"><p>Zweiter   Abfall</p><p>mit Zusatz</p></div>
    <div class="wysiwyg"><p>Restmülltonne</p></div>
  </div>
</div></div>
<div class="grid md:grid-cols-2 gap-4-em"><div class="wysiwyg"><p>Ohne Weg</p></div></div>
</body></html>
"""

STAND = date(2026, 12, 23)


def test_liest_abfallart_und_weg():
    eintraege = eintraege_lesen(SEITE, STAND)
    assert eintraege == [
        Eintrag(
            abfallart="Testabfall, auch klein",
            entsorgungsweg="Wertstoffhof, Fachhandel",
            stand=STAND,
        ),
        Eintrag(abfallart="Zweiter Abfall mit Zusatz", entsorgungsweg="Restmülltonne", stand=STAND),
    ]


def test_ueberspringt_bloecke_ohne_zwei_spalten():
    abfallarten = [e.abfallart for e in eintraege_lesen(SEITE, STAND)]
    assert "Ohne Weg" not in abfallarten


def test_laden_nutzt_uebergebene_funktion():
    aufrufe: list[str] = []

    def holen(url: str) -> str:
        aufrufe.append(url)
        return SEITE

    eintraege = laden("https://beispiel.invalid/abc", STAND, holen)
    assert aufrufe == ["https://beispiel.invalid/abc"]
    assert len(eintraege) == 2


def test_csv_mit_semikolon(tmp_path):
    ziel = tmp_path / "daten" / "abfall-abc.csv"
    csv_schreiben(eintraege_lesen(SEITE, STAND), ziel)
    with ziel.open(encoding="utf-8", newline="") as datei:
        zeilen = list(csv.DictReader(datei, delimiter=";"))
    assert zeilen[0] == {
        "abfallart": "Testabfall, auch klein",
        "entsorgungsweg": "Wertstoffhof, Fachhandel",
        "stand": "2026-12-23",
    }
