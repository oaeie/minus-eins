"""Vergleicht die Erkennung mit den Antworten, die du selbst beschriftet hast."""

import csv
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel

from minus_eins.erkennen import ErkennungFehlgeschlagen
from minus_eins.modelle import GEFAHRGUT, Erkennung, Kategorie, Verbrauch


class Fall(BaseModel):
    """Eine Zeile aus testset/faelle.csv."""

    datei: str
    namen: list[str]
    kategorie: Kategorie
    enthaelt_akku: bool

    @property
    def ist_gefahrgut(self) -> bool:
        return self.kategorie in GEFAHRGUT or self.enthaelt_akku


class Ergebnis(BaseModel):
    fall: Fall
    erkennung: Erkennung | None
    verbrauch: Verbrauch
    fehler: str = ""

    @property
    def richtig(self) -> bool:
        if self.erkennung is None:
            return False
        name = self.erkennung.gegenstand.casefold()
        name_passt = any(n.casefold() in name for n in self.fall.namen)
        return name_passt and self.erkennung.kategorie == self.fall.kategorie

    @property
    def gefahrgut_uebersehen(self) -> bool:
        """Der teure Fehler: gefährlich, aber als harmlos erkannt."""
        return (
            self.fall.ist_gefahrgut
            and self.erkennung is not None
            and not self.erkennung.ist_gefahrgut
        )


class Bericht(BaseModel):
    modell_id: str
    ergebnisse: list[Ergebnis]

    @property
    def richtig(self) -> int:
        return sum(e.richtig for e in self.ergebnisse)

    @property
    def uebersehen(self) -> list[Ergebnis]:
        return [e for e in self.ergebnisse if e.gefahrgut_uebersehen]

    def kosten(self, preis_input: float, preis_output: float) -> float:
        """Dollar für den ganzen Lauf. Preise gelten pro 1 Mio. Tokens."""
        rein = sum(e.verbrauch.input_tokens for e in self.ergebnisse)
        raus = sum(e.verbrauch.output_tokens for e in self.ergebnisse)
        return (rein * preis_input + raus * preis_output) / 1_000_000


def faelle_laden(csv_pfad: Path) -> list[Fall]:
    with csv_pfad.open(encoding="utf-8-sig", newline="") as datei:
        return [
            Fall(
                datei=zeile["datei"].strip(),
                namen=[n.strip() for n in zeile["namen"].split("|") if n.strip()],
                kategorie=Kategorie(zeile["kategorie"].strip()),
                enthaelt_akku=zeile["enthaelt_akku"].strip().casefold() == "ja",
            )
            for zeile in csv.DictReader(datei, delimiter=";")
        ]


def messen(
    faelle: list[Fall],
    modell_id: str,
    erkenne: Callable[[str], tuple[Erkennung, Verbrauch]],
) -> Bericht:
    ergebnisse = []
    for fall in faelle:
        try:
            erkennung, verbrauch = erkenne(fall.datei)
            ergebnisse.append(Ergebnis(fall=fall, erkennung=erkennung, verbrauch=verbrauch))
        except ErkennungFehlgeschlagen as fehler:
            ergebnisse.append(
                Ergebnis(fall=fall, erkennung=None, verbrauch=Verbrauch(), fehler=str(fehler))
            )
    return Bericht(modell_id=modell_id, ergebnisse=ergebnisse)
