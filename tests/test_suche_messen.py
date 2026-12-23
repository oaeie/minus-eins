from pathlib import Path

from minus_eins.suche_messen import Suchfall, suche_messen, suchfaelle_laden

BEISPIEL = Path(__file__).parent.parent / "testset" / "suchfaelle-beispiel.csv"


def treffer(*abfallarten: str) -> list[str]:
    return list(abfallarten)


def test_beispieldatei_ist_lesbar():
    faelle = suchfaelle_laden(BEISPIEL)
    assert faelle[0] == Suchfall(anfrage="Toaster", erwartet=["Elektrokleingeräte"])
    assert len(faelle[1].erwartet) == 2


def test_treffer_unter_den_ersten_fuenf():
    faelle = [
        Suchfall(anfrage="a", erwartet=["Ziel"]),
        Suchfall(anfrage="b", erwartet=["Ziel"]),
        Suchfall(anfrage="c", erwartet=["Ziel"]),
    ]
    antworten = {
        "a": treffer("Ziel"),
        "b": treffer("1", "2", "3", "4", "Ziel"),
        "c": treffer("1", "2", "3", "4", "5", "Ziel"),  # Platz 6 zählt nicht
    }
    bericht = suche_messen(faelle, lambda anfrage: antworten[anfrage])
    assert [e.platz for e in bericht.ergebnisse] == [1, 5, None]
    assert bericht.richtig == 2
    assert round(bericht.trefferquote, 2) == 0.67


def test_vergleich_ignoriert_gross_und_kleinschreibung():
    bericht = suche_messen(
        [Suchfall(anfrage="x", erwartet=["Elektrokleingeräte"])],
        lambda _: treffer("elektrokleingeräte"),
    )
    assert bericht.richtig == 1


def test_eine_von_mehreren_erwarteten_reicht():
    bericht = suche_messen(
        [Suchfall(anfrage="x", erwartet=["A", "B"])],
        lambda _: treffer("B"),
    )
    assert bericht.ergebnisse[0].platz == 1
