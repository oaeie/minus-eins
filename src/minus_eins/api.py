"""Vertrag zwischen Backend und App. Die App erzeugt ihre Typen aus diesem Schema.

Ablauf (Etappe 4): Upload-Ziel holen, Foto direkt nach S3 laden, Analyse anfordern, dann
gibt der Nutzer frei oder verwirft. Ohne Freigabe passiert nichts.
"""

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from pydantic.json_schema import models_json_schema

from minus_eins.modelle import Erkennung, Vorschlag
from minus_eins.pruefen import Pruefergebnis


class UploadZiel(BaseModel):
    """Signierte URL für den direkten Upload nach S3. Das Foto geht nie durch die Lambda."""

    url: str
    schluessel: str


class AnalyseAnfrage(BaseModel):
    schluessel: str


class Analyse(BaseModel):
    id: str
    erkennung: Erkennung
    vorschlag: Vorschlag
    pruefung: Pruefergebnis


class Entscheidung(BaseModel):
    id: str
    freigegeben: bool


MODELLE: list[type[BaseModel]] = [UploadZiel, AnalyseAnfrage, Analyse, Entscheidung]


def schema() -> dict[str, Any]:
    _, gesamt = models_json_schema([(m, "validation") for m in MODELLE], title="Minus Eins API")
    return gesamt


def schema_schreiben(ziel: Path) -> None:
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(json.dumps(schema(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
