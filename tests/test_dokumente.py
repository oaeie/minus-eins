import json
from datetime import date

from minus_eins.abfall_abc import Eintrag, csv_schreiben
from minus_eins.dokumente import (
    als_prompt_text,
    dateiname,
    dokumente_schreiben,
    eintraege_laden,
)

STAND = date(2026, 12, 23)
EINTRAEGE = [
    Eintrag(abfallart="Testabfall, groß & klein", entsorgungsweg="Wertstoffhof", stand=STAND),
    Eintrag(abfallart="Öl/Fett", entsorgungsweg="Schadstoffsammlung", stand=STAND),
    Eintrag(abfallart="Öl Fett", entsorgungsweg="Restmülltonne", stand=STAND),
]


def test_dateiname_ohne_sonderzeichen():
    assert dateiname("Testabfall, groß & klein") == "testabfall-gross-klein"
    assert dateiname("Öl/Fett") == "oel-fett"


def test_csv_hin_und_zurueck(tmp_path):
    pfad = tmp_path / "abfall-abc.csv"
    csv_schreiben(EINTRAEGE, pfad)
    assert eintraege_laden(pfad) == EINTRAEGE


def test_ein_dokument_und_metadaten_pro_eintrag(tmp_path):
    anzahl = dokumente_schreiben(EINTRAEGE, tmp_path, quelle="https://beispiel.invalid/abc")
    assert anzahl == 3
    text = (tmp_path / "testabfall-gross-klein.txt").read_text(encoding="utf-8")
    assert "Testabfall, groß & klein" in text
    assert "Wertstoffhof" in text
    meta = json.loads(
        (tmp_path / "testabfall-gross-klein.txt.metadata.json").read_text(encoding="utf-8")
    )
    assert meta == {
        "metadataAttributes": {
            "abfallart": "Testabfall, groß & klein",
            "entsorgungsweg": "Wertstoffhof",
            "stand": "2026-12-23",
            "quelle": "https://beispiel.invalid/abc",
        }
    }


def test_gleiche_dateinamen_werden_nummeriert(tmp_path):
    dokumente_schreiben(EINTRAEGE, tmp_path, quelle="q")
    assert (tmp_path / "oel-fett.txt").exists()
    assert (tmp_path / "oel-fett-2.txt").exists()


def test_alte_dokumente_werden_ersetzt(tmp_path):
    (tmp_path / "veraltet.txt").write_text("alt", encoding="utf-8")
    (tmp_path / "veraltet.txt.metadata.json").write_text("{}", encoding="utf-8")
    dokumente_schreiben(EINTRAEGE[:1], tmp_path, quelle="q")
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "testabfall-gross-klein.txt",
        "testabfall-gross-klein.txt.metadata.json",
    ]


def test_prompt_text_enthaelt_jeden_eintrag_als_zeile():
    text = als_prompt_text(EINTRAEGE)
    assert text.splitlines() == [
        "- Testabfall, groß & klein: Wertstoffhof",
        "- Öl/Fett: Schadstoffsammlung",
        "- Öl Fett: Restmülltonne",
    ]
