"""Abfall-ABC der Stadt einmal laden und als CSV ablegen.

Die Seite zeigt jeden Eintrag als Block mit zwei Spalten: links die Abfallart, rechts der
Entsorgungsweg. Ein Datum für den Stand steht nicht auf der Seite, deshalb gilt das Abrufdatum.
Der Inhalt der Seite ist reiner Text: Er wird gespeichert, nie als Anweisung gelesen.
"""

import csv
import urllib.request
from collections.abc import Callable
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

from pydantic import BaseModel

QUELLE = "https://www.bad-homburg.de/de/stadt/betriebshof/abfallmanagement/abfall-abc"
SPALTEN: list[str] = ["abfallart", "entsorgungsweg", "stand"]


class Eintrag(BaseModel):
    abfallart: str
    entsorgungsweg: str
    stand: date


class _Leser(HTMLParser):
    """Sammelt den Text der Spalten `wysiwyg` innerhalb jedes Blocks `md:grid-cols-2`."""

    def __init__(self) -> None:
        super().__init__()
        self.bloecke: list[list[str]] = []
        self._tiefe = 0  # verschachtelte <div>, solange wir in einem Block sind
        self._spalte_ab: int | None = None  # Tiefe, auf der die aktuelle Spalte begann
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("p", "br"):  # Absätze und Umbrüche trennen Wörter
            self._text.append(" ")
        if tag != "div":
            return
        klassen = (dict(attrs).get("class") or "").split()
        if self._tiefe == 0:
            if "md:grid-cols-2" in klassen:
                self._tiefe = 1
                self.bloecke.append([])
            return
        self._tiefe += 1
        if "wysiwyg" in klassen and self._spalte_ab is None:
            self._spalte_ab = self._tiefe
            self._text = []

    def handle_endtag(self, tag: str) -> None:
        if tag != "div" or self._tiefe == 0:
            return
        if self._spalte_ab == self._tiefe:
            self.bloecke[-1].append(" ".join("".join(self._text).split()))
            self._spalte_ab = None
        self._tiefe -= 1

    def handle_data(self, data: str) -> None:
        if self._spalte_ab is not None:
            self._text.append(data)


def eintraege_lesen(html: str, stand: date) -> list[Eintrag]:
    leser = _Leser()
    leser.feed(html)
    return [
        Eintrag(abfallart=block[0], entsorgungsweg=block[1], stand=stand)
        for block in leser.bloecke
        if len(block) == 2 and block[0] and block[1]
    ]


def _holen(url: str) -> str:
    anfrage = urllib.request.Request(url, headers={"User-Agent": "minus-eins-demo"})
    with urllib.request.urlopen(anfrage, timeout=30) as antwort:
        return antwort.read().decode("utf-8")


def laden(url: str, stand: date, holen: Callable[[str], str] = _holen) -> list[Eintrag]:
    return eintraege_lesen(holen(url), stand)


def csv_schreiben(eintraege: list[Eintrag], ziel: Path) -> None:
    ziel.parent.mkdir(parents=True, exist_ok=True)
    with ziel.open("w", encoding="utf-8", newline="") as datei:
        schreiber = csv.DictWriter(datei, fieldnames=SPALTEN, delimiter=";")
        schreiber.writeheader()
        for e in eintraege:
            schreiber.writerow(e.model_dump(mode="json"))
