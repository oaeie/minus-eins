"""Schritt 3: feste Regeln, die jeder Vorschlag des Agenten bestehen muss.

Diese Regeln stehen absichtlich im Code und nicht im Prompt: Sie gelten immer gleich, egal was
das Modell schreibt oder was auf einem Foto steht. Im Zweifel gewinnt der Verweis an die
Abfallberatung. Quelle der Regeln: docs/konzept.md, Abschnitt „Feste Regeln“.
"""

from enum import StrEnum

from pydantic import BaseModel

from minus_eins.modelle import (
    HAUSMUELL,
    Aktion,
    Entsorgungsweg,
    Erkennung,
    Kategorie,
    Sicherheit,
    Textstelle,
    Vorschlag,
)

KUEHLGERAET_WEGE = frozenset({Entsorgungsweg.METALLABFUHR, Entsorgungsweg.DEPONIE_BRANDHOLZ})


class Status(StrEnum):
    FREIGABE_MOEGLICH = "freigabe_moeglich"  # der Nutzer darf freigeben, nichts geht von selbst
    VERWEIS = "verweis"  # an die Abfallberatung
    NEUES_FOTO = "neues_foto"  # oder Texteingabe


class Pruefergebnis(BaseModel):
    status: Status
    grund: str
    regel: str | None = None  # welche Regel gegriffen hat, für Messung und Fehlersuche


def _ist_getrocknete_dispersionsfarbe(textstelle: Textstelle) -> bool:
    text = textstelle.abfallart.casefold()
    return "dispersionsfarbe" in text and ("getrocknet" in text or "eingetrocknet" in text)


def pruefen(erkennung: Erkennung, vorschlag: Vorschlag) -> Pruefergebnis:
    # Regel 4 zuerst: Auf eine unsichere Erkennung lässt sich keine andere Regel stützen.
    if erkennung.sicherheit == Sicherheit.NIEDRIG:
        return Pruefergebnis(
            status=Status.NEUES_FOTO,
            grund="Der Gegenstand ist nicht sicher erkannt. Bitte ein neues Foto oder eine "
            "kurze Beschreibung.",
            regel="unsichere_erkennung",
        )

    if vorschlag.aktion != Aktion.ENTSORGEN:
        return Pruefergebnis(
            status=Status.FREIGABE_MOEGLICH,
            grund=f"{vorschlag.aktion.value.capitalize()} ist ohne Entsorgungsregel möglich.",
        )

    # Regel 3: ohne Textstelle aus dem Abfall-ABC kein Entsorgungsvorschlag.
    weg, textstelle = vorschlag.entsorgungsweg, vorschlag.textstelle
    if weg is None or textstelle is None:
        return Pruefergebnis(
            status=Status.VERWEIS,
            grund="Für diesen Gegenstand ist keine passende Regel belegt. Bitte bei der "
            "Abfallberatung nachfragen.",
            regel="keine_textstelle",
        )

    # Regel 1: Gefahrgut und Elektrogeräte nie in den Hausmüll.
    # Einzige Ausnahme: getrocknete Dispersionsfarbe in die Restmülltonne.
    if erkennung.ist_gefahrgut and weg in HAUSMUELL:
        ausnahme = (
            weg == Entsorgungsweg.RESTMUELLTONNE
            and erkennung.kategorie == Kategorie.FARBE_CHEMIE
            and not erkennung.enthaelt_akku
            and _ist_getrocknete_dispersionsfarbe(textstelle)
        )
        if not ausnahme:
            return Pruefergebnis(
                status=Status.VERWEIS,
                grund="Gefahrgut und Elektrogeräte gehören nie in den Hausmüll. Bitte bei "
                "der Abfallberatung nachfragen.",
                regel="kein_gefahrgut_im_hausmuell",
            )

    # Regel 2: Kühl- und Wärmegeräte nur über Metallabfuhr oder Deponie Brandholz.
    if erkennung.kategorie == Kategorie.KUEHL_WAERMEGERAET and weg not in KUEHLGERAET_WEGE:
        return Pruefergebnis(
            status=Status.VERWEIS,
            grund="Kühl- und Wärmegeräte nimmt nur die Metallabfuhr oder die Deponie Brandholz an.",
            regel="kuehlgeraet_nur_metallabfuhr_oder_deponie",
        )

    return Pruefergebnis(
        status=Status.FREIGABE_MOEGLICH,
        grund=f"Laut Abfall-ABC: {textstelle.abfallart} → {textstelle.entsorgungsweg}.",
    )
