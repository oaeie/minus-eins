"""Messung für Etappe 2: Steht die richtige Regel unter den ersten Treffern der Suche?

Die Suche wird als Funktion übergeben. Im Test ist das eine Attrappe, später `regeln_suchen`
mit der Retrieve API. Sie liefert die gefundenen Abfallarten, beste zuerst.
"""

import csv
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel


class Suchfall(BaseModel):
    """Eine Zeile aus testset/suchfaelle.csv. Jede der erwarteten Abfallarten zählt als richtig."""

    anfrage: str
    erwartet: list[str]


class Suchergebnis(BaseModel):
    fall: Suchfall
    gefunden: list[str]
    platz: int | None  # 1 = erster Treffer, None = nicht unter den ersten k


class Suchbericht(BaseModel):
    k: int
    ergebnisse: list[Suchergebnis]

    @property
    def richtig(self) -> int:
        return sum(1 for e in self.ergebnisse if e.platz is not None)

    @property
    def trefferquote(self) -> float:
        return self.richtig / len(self.ergebnisse) if self.ergebnisse else 0.0


def suchfaelle_laden(pfad: Path) -> list[Suchfall]:
    with pfad.open(encoding="utf-8-sig", newline="") as datei:
        return [
            Suchfall(
                anfrage=zeile["anfrage"].strip(),
                erwartet=[e.strip() for e in zeile["erwartet"].split("|") if e.strip()],
            )
            for zeile in csv.DictReader(datei, delimiter=";")
        ]


def _platz(fall: Suchfall, gefunden: list[str], k: int) -> int | None:
    erwartet = {e.casefold() for e in fall.erwartet}
    for i, abfallart in enumerate(gefunden[:k], start=1):
        if abfallart.casefold() in erwartet:
            return i
    return None


def suche_messen(
    faelle: list[Suchfall], suchen: Callable[[str], list[str]], k: int = 5
) -> Suchbericht:
    ergebnisse = []
    for fall in faelle:
        gefunden = suchen(fall.anfrage)
        platz = _platz(fall, gefunden, k)
        ergebnisse.append(Suchergebnis(fall=fall, gefunden=gefunden, platz=platz))
    return Suchbericht(k=k, ergebnisse=ergebnisse)
