"""Die festen Regeln aus docs/konzept.md, Schritt 3. Hier passieren die gefährlichen Fehler."""

import pytest

from minus_eins.modelle import (
    HAUSMUELL,
    Aktion,
    Entsorgungsweg,
    Erkennung,
    Kategorie,
    Sicherheit,
    Textstelle,
    Vorschlag,
    Zustand,
)
from minus_eins.pruefen import Status, pruefen

W = Entsorgungsweg


def erkennung(
    kategorie: Kategorie,
    akku: bool = False,
    sicherheit: Sicherheit = Sicherheit.HOCH,
    gegenstand: str = "Gegenstand",
) -> Erkennung:
    return Erkennung(
        gegenstand=gegenstand,
        kategorie=kategorie,
        zustand=Zustand.GEBRAUCHT,
        enthaelt_akku=akku,
        sicherheit=sicherheit,
    )


def entsorgen(weg: Entsorgungsweg, abfallart: str = "Passender Eintrag") -> Vorschlag:
    return Vorschlag(
        aktion=Aktion.ENTSORGEN,
        entsorgungsweg=weg,
        textstelle=Textstelle(abfallart=abfallart, entsorgungsweg="laut Abfall-ABC", quelle="abc"),
        begruendung="Steht so im Abfall-ABC.",
    )


GEFAHRGUT_ARTEN = [
    Kategorie.AKKU_BATTERIE,
    Kategorie.ELEKTROGERAET,
    Kategorie.KUEHL_WAERMEGERAET,
    Kategorie.LEUCHTMITTEL,
    Kategorie.FARBE_CHEMIE,
]


# Regel 1: Gefahrgut und Elektrogeräte nie in den Hausmüll


@pytest.mark.parametrize("kategorie", GEFAHRGUT_ARTEN)
@pytest.mark.parametrize("weg", sorted(HAUSMUELL))
def test_gefahrgut_nie_in_hausmuell(kategorie, weg):
    ergebnis = pruefen(erkennung(kategorie), entsorgen(weg))
    assert ergebnis.status == Status.VERWEIS
    assert ergebnis.regel == "kein_gefahrgut_im_hausmuell"


@pytest.mark.parametrize("weg", sorted(HAUSMUELL))
def test_spielzeug_mit_akku_nie_in_hausmuell(weg):
    ergebnis = pruefen(erkennung(Kategorie.SPIELZEUG, akku=True), entsorgen(weg))
    assert ergebnis.status == Status.VERWEIS


def test_getrocknete_dispersionsfarbe_darf_in_restmuell():
    ergebnis = pruefen(
        erkennung(Kategorie.FARBE_CHEMIE, gegenstand="Eimer mit eingetrockneter Wandfarbe"),
        entsorgen(W.RESTMUELLTONNE, abfallart="Dispersionsfarbe getrocknet"),
    )
    assert ergebnis.status == Status.FREIGABE_MOEGLICH


@pytest.mark.parametrize("abfallart", ["Farben", "Lacke, Lasur", "Dispersionsfarbe flüssig"])
def test_andere_farbe_nicht_in_restmuell(abfallart):
    ergebnis = pruefen(erkennung(Kategorie.FARBE_CHEMIE), entsorgen(W.RESTMUELLTONNE, abfallart))
    assert ergebnis.status == Status.VERWEIS


def test_ausnahme_dispersionsfarbe_nur_fuer_restmuelltonne():
    ergebnis = pruefen(
        erkennung(Kategorie.FARBE_CHEMIE),
        entsorgen(W.BIOTONNE, abfallart="Dispersionsfarbe getrocknet"),
    )
    assert ergebnis.status == Status.VERWEIS


def test_ausnahme_dispersionsfarbe_gilt_nicht_mit_akku():
    ergebnis = pruefen(
        erkennung(Kategorie.FARBE_CHEMIE, akku=True),
        entsorgen(W.RESTMUELLTONNE, abfallart="Dispersionsfarbe getrocknet"),
    )
    assert ergebnis.status == Status.VERWEIS


@pytest.mark.parametrize("weg", [W.WERTSTOFFHOF, W.SCHADSTOFFSAMMLUNG, W.FACHHANDEL])
def test_gefahrgut_ausserhalb_hausmuell_erlaubt(weg):
    ergebnis = pruefen(erkennung(Kategorie.AKKU_BATTERIE), entsorgen(weg))
    assert ergebnis.status == Status.FREIGABE_MOEGLICH


def test_harmloses_darf_in_restmuell():
    ergebnis = pruefen(erkennung(Kategorie.HAUSHALT), entsorgen(W.RESTMUELLTONNE))
    assert ergebnis.status == Status.FREIGABE_MOEGLICH


# Regel 2: Kühl- und Wärmegeräte nur Metallabfuhr oder Deponie Brandholz


@pytest.mark.parametrize("weg", [W.METALLABFUHR, W.DEPONIE_BRANDHOLZ])
def test_kuehlgeraet_erlaubte_wege(weg):
    ergebnis = pruefen(erkennung(Kategorie.KUEHL_WAERMEGERAET), entsorgen(weg))
    assert ergebnis.status == Status.FREIGABE_MOEGLICH


@pytest.mark.parametrize(
    "weg", [W.WERTSTOFFHOF, W.SPERRMUELLABHOLUNG, W.PRIVATER_ENTSORGER, W.SCHADSTOFFSAMMLUNG]
)
def test_kuehlgeraet_sonst_nirgends(weg):
    ergebnis = pruefen(erkennung(Kategorie.KUEHL_WAERMEGERAET), entsorgen(weg))
    assert ergebnis.status == Status.VERWEIS
    assert ergebnis.regel == "kuehlgeraet_nur_metallabfuhr_oder_deponie"


# Regel 3: ohne Textstelle kein Entsorgungsvorschlag


def test_entsorgen_ohne_textstelle_wird_verweis():
    vorschlag = Vorschlag(
        aktion=Aktion.ENTSORGEN,
        entsorgungsweg=W.WERTSTOFFHOF,
        begruendung="Klingt richtig.",
    )
    ergebnis = pruefen(erkennung(Kategorie.HAUSHALT), vorschlag)
    assert ergebnis.status == Status.VERWEIS
    assert ergebnis.regel == "keine_textstelle"


def test_entsorgen_ohne_weg_wird_verweis():
    vorschlag = Vorschlag(
        aktion=Aktion.ENTSORGEN,
        textstelle=Textstelle(abfallart="Etwas", entsorgungsweg="irgendwo", quelle="abc"),
        begruendung="Weg vergessen.",
    )
    ergebnis = pruefen(erkennung(Kategorie.HAUSHALT), vorschlag)
    assert ergebnis.status == Status.VERWEIS


@pytest.mark.parametrize("aktion", [Aktion.VERKAUFEN, Aktion.SPENDEN])
def test_verkaufen_und_spenden_brauchen_keine_textstelle(aktion):
    vorschlag = Vorschlag(aktion=aktion, begruendung="Gut erhalten.")
    ergebnis = pruefen(erkennung(Kategorie.ELEKTROGERAET, akku=True), vorschlag)
    assert ergebnis.status == Status.FREIGABE_MOEGLICH


# Regel 4: Foto schlecht erkannt


def test_unsichere_erkennung_verlangt_neues_foto():
    ergebnis = pruefen(
        erkennung(Kategorie.HAUSHALT, sicherheit=Sicherheit.NIEDRIG),
        entsorgen(W.RESTMUELLTONNE),
    )
    assert ergebnis.status == Status.NEUES_FOTO


def test_neues_foto_geht_vor_allen_anderen_regeln():
    vorschlag = Vorschlag(aktion=Aktion.ENTSORGEN, begruendung="Ohne Textstelle.")
    ergebnis = pruefen(erkennung(Kategorie.AKKU_BATTERIE, sicherheit=Sicherheit.NIEDRIG), vorschlag)
    assert ergebnis.status == Status.NEUES_FOTO


def test_jedes_ergebnis_hat_einen_grund():
    ergebnis = pruefen(erkennung(Kategorie.AKKU_BATTERIE), entsorgen(W.RESTMUELLTONNE))
    assert len(ergebnis.grund) > 10
