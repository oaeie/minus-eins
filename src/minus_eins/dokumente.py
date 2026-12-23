"""Abfall-ABC als Dokumente für die Knowledge Base und als Text für den Gegentest.

Ein Dokument pro Eintrag, damit beim Zerteilen (Chunking) nie zwei Abfallarten in einem Stück
landen. Daneben liegt je eine `<datei>.metadata.json`: So kann die Suche später nach Feldern
filtern, und die Antwort nennt Quelle und Stand.
"""

import csv
import json
import re
from datetime import date
from pathlib import Path

from minus_eins.abfall_abc import Eintrag

_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def dateiname(abfallart: str) -> str:
    text = abfallart.casefold().translate(_UMLAUTE)
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def eintraege_laden(pfad: Path) -> list[Eintrag]:
    with pfad.open(encoding="utf-8", newline="") as datei:
        return [
            Eintrag(
                abfallart=zeile["abfallart"],
                entsorgungsweg=zeile["entsorgungsweg"],
                stand=date.fromisoformat(zeile["stand"]),
            )
            for zeile in csv.DictReader(datei, delimiter=";")
        ]


def dokumente_schreiben(eintraege: list[Eintrag], ordner: Path, quelle: str) -> int:
    """Schreibt den Ordner neu. Alte Dateien fallen weg, damit keine veraltete Regel bleibt."""
    ordner.mkdir(parents=True, exist_ok=True)
    for alt in ordner.glob("*.txt*"):
        alt.unlink()

    vergeben: dict[str, int] = {}
    for e in eintraege:
        name = dateiname(e.abfallart)
        vergeben[name] = vergeben.get(name, 0) + 1
        if vergeben[name] > 1:
            name = f"{name}-{vergeben[name]}"
        text = (
            f"Abfallart: {e.abfallart}\n"
            f"Entsorgungsweg: {e.entsorgungsweg}\n"
            f"Quelle: Abfall-ABC Bad Homburg, Stand {e.stand.isoformat()}\n"
        )
        (ordner / f"{name}.txt").write_text(text, encoding="utf-8")
        metadaten = {
            "metadataAttributes": {
                "abfallart": e.abfallart,
                "entsorgungsweg": e.entsorgungsweg,
                "stand": e.stand.isoformat(),
                "quelle": quelle,
            }
        }
        (ordner / f"{name}.txt.metadata.json").write_text(
            json.dumps(metadaten, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return len(eintraege)


def als_prompt_text(eintraege: list[Eintrag]) -> str:
    """Alle Einträge als eine Liste für den Gegentest: alles im Prompt statt Suche."""
    return "\n".join(f"- {e.abfallart}: {e.entsorgungsweg}" for e in eintraege)
