"""Datenmodelle. Pydantic prüft zur Laufzeit, was TypeScript nur beim Bauen prüft."""

from enum import StrEnum

from pydantic import BaseModel, Field


class Kategorie(StrEnum):
    AKKU_BATTERIE = "akku_batterie"
    ELEKTROGERAET = "elektrogeraet"
    KUEHL_WAERMEGERAET = "kuehl_waermegeraet"
    LEUCHTMITTEL = "leuchtmittel"
    FARBE_CHEMIE = "farbe_chemie"
    TEXTIL = "textil"
    MOEBEL = "moebel"
    MEDIEN = "medien"
    SPIELZEUG = "spielzeug"
    HAUSHALT = "haushalt"
    VERPACKUNG = "verpackung"
    SONSTIGES = "sonstiges"


# Darf nie im Hausmüll landen. Ein Spielzeug mit Akku zählt über `enthaelt_akku` dazu.
GEFAHRGUT = frozenset(
    {
        Kategorie.AKKU_BATTERIE,
        Kategorie.ELEKTROGERAET,
        Kategorie.KUEHL_WAERMEGERAET,
        Kategorie.LEUCHTMITTEL,
        Kategorie.FARBE_CHEMIE,
    }
)


class Zustand(StrEnum):
    NEUWERTIG = "neuwertig"
    GEBRAUCHT = "gebraucht"
    BESCHAEDIGT = "beschaedigt"
    UNKLAR = "unklar"


class Sicherheit(StrEnum):
    HOCH = "hoch"
    MITTEL = "mittel"
    NIEDRIG = "niedrig"


class Erkennung(BaseModel):
    """Was auf dem Foto zu sehen ist. Noch kein Vorschlag, wohin damit."""

    gegenstand: str = Field(min_length=2, max_length=80)
    kategorie: Kategorie
    zustand: Zustand
    enthaelt_akku: bool
    sicherheit: Sicherheit

    @property
    def ist_gefahrgut(self) -> bool:
        return self.kategorie in GEFAHRGUT or self.enthaelt_akku


class Verbrauch(BaseModel):
    """Kosten und Dauer eines Aufrufs, inklusive Wiederholung."""

    input_tokens: int = 0
    output_tokens: int = 0
    millisekunden: int = 0


class Aktion(StrEnum):
    VERKAUFEN = "verkaufen"
    SPENDEN = "spenden"
    ENTSORGEN = "entsorgen"


class Entsorgungsweg(StrEnum):
    """Die Wege aus dem Abfall-ABC, zu festen Werten zusammengefasst."""

    RESTMUELLTONNE = "restmuelltonne"
    BIOTONNE = "biotonne"
    ALTPAPIERTONNE = "altpapiertonne"
    GELBER_SACK = "gelber_sack"
    WERTSTOFFHOF = "wertstoffhof"
    SCHADSTOFFSAMMLUNG = "schadstoffsammlung"
    METALLABFUHR = "metallabfuhr"
    DEPONIE_BRANDHOLZ = "deponie_brandholz"
    SPERRMUELLABHOLUNG = "sperrmuellabholung"
    GRUENABFUHR = "gruenabfuhr"
    ALTKLEIDERSAMMLUNG = "altkleidersammlung"
    FACHHANDEL = "fachhandel"
    PRIVATER_ENTSORGER = "privater_entsorger"


# Die Tonnen am Haus. Gefahrgut darf in keine davon.
HAUSMUELL = frozenset(
    {
        Entsorgungsweg.RESTMUELLTONNE,
        Entsorgungsweg.BIOTONNE,
        Entsorgungsweg.ALTPAPIERTONNE,
        Entsorgungsweg.GELBER_SACK,
    }
)


class Textstelle(BaseModel):
    """Ein Treffer aus dem Abfall-ABC, auf den sich ein Vorschlag stützt."""

    abfallart: str
    entsorgungsweg: str
    quelle: str


class Vorschlag(BaseModel):
    """Was der Agent vorschlägt. Wird vor der Anzeige von `pruefen` kontrolliert."""

    aktion: Aktion
    entsorgungsweg: Entsorgungsweg | None = None
    textstelle: Textstelle | None = None
    begruendung: str = Field(min_length=2, max_length=500)
