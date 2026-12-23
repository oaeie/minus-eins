"""Kommandozeile: `minus-eins erkennen <foto>`, `messen`, `abfall-abc` und `dokumente`."""

import argparse
import os
import sys
from datetime import date, datetime
from pathlib import Path
from statistics import median

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv

from minus_eins import abfall_abc, dokumente
from minus_eins.bild import foto_vorbereiten
from minus_eins.erkennen import ErkennungFehlgeschlagen, erkennen
from minus_eins.messen import Bericht, faelle_laden, messen

TESTSET = Path("testset")
ERGEBNISSE = Path("ergebnisse")
DATEN = Path("daten")


def main() -> None:
    load_dotenv(Path(".env"))
    parser = argparse.ArgumentParser(prog="minus-eins")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    foto = befehle.add_parser("erkennen", help="ein Foto erkennen")
    foto.add_argument("pfad", type=Path)
    befehle.add_parser("messen", help="ganzes Testset auswerten")
    befehle.add_parser("abfall-abc", help="Abfall-ABC der Stadt laden, nach daten/")
    befehle.add_parser("dokumente", help="ein Dokument pro Eintrag, nach daten/dokumente/")
    args = parser.parse_args()

    try:
        if args.befehl == "erkennen":
            _erkennen(args.pfad)
        elif args.befehl == "abfall-abc":
            _abfall_abc()
        elif args.befehl == "dokumente":
            _dokumente()
        else:
            _messen()
    except FileNotFoundError as fehler:
        sys.exit(f"Datei nicht gefunden: {fehler.filename}")
    except ErkennungFehlgeschlagen as fehler:
        sys.exit(f"Keine gültige Antwort vom Modell: {fehler}")
    except (BotoCoreError, ClientError) as fehler:
        sys.exit(f"AWS-Fehler: {fehler}\nProfil, Region und Rechte prüfen (README).")


def _abfall_abc() -> None:
    eintraege = abfall_abc.laden(abfall_abc.QUELLE, date.today())
    if not eintraege:
        sys.exit("Keine Einträge gefunden. Hat sich der Aufbau der Seite geändert?")
    ziel = DATEN / "abfall-abc.csv"
    abfall_abc.csv_schreiben(eintraege, ziel)
    print(f"{len(eintraege)} Einträge gespeichert: {ziel}")


def _dokumente() -> None:
    eintraege = dokumente.eintraege_laden(DATEN / "abfall-abc.csv")
    ziel = DATEN / "dokumente"
    anzahl = dokumente.dokumente_schreiben(eintraege, ziel, quelle=abfall_abc.QUELLE)
    print(f"{anzahl} Dokumente mit Metadaten gespeichert: {ziel}/")


def _verbindung():
    modell_id = os.environ.get("MODELL_ID")
    if not modell_id:
        sys.exit("MODELL_ID fehlt. Zuerst: cp .env.example .env")
    region = os.environ.get("AWS_REGION", "eu-central-1")
    return boto3.client("bedrock-runtime", region_name=region), modell_id


def _erkennen(pfad: Path) -> None:
    jpeg = foto_vorbereiten(pfad)
    client, modell_id = _verbindung()
    erkennung, verbrauch = erkennen(client, modell_id, jpeg)
    print(erkennung.model_dump_json(indent=2))
    print(
        f"{verbrauch.input_tokens} + {verbrauch.output_tokens} Tokens, "
        f"{verbrauch.millisekunden} ms",
        file=sys.stderr,
    )


def _messen() -> None:
    faelle = faelle_laden(TESTSET / "faelle.csv")
    if not faelle:
        sys.exit("testset/faelle.csv ist leer. Format: testset/beispiel.csv")
    # Erst alle Fotos lesen, damit ein fehlendes Foto keinen halben Lauf kostet.
    fotos = {f.datei: foto_vorbereiten(TESTSET / "fotos" / f.datei) for f in faelle}

    client, modell_id = _verbindung()
    bericht = messen(faelle, modell_id, lambda datei: erkennen(client, modell_id, fotos[datei]))

    ERGEBNISSE.mkdir(exist_ok=True)
    ziel = ERGEBNISSE / f"{datetime.now():%Y-%m-%d_%H%M%S}.json"
    ziel.write_text(bericht.model_dump_json(indent=2), encoding="utf-8")
    _ausgeben(bericht, ziel)


def _ausgeben(bericht: Bericht, ziel: Path) -> None:
    for e in bericht.ergebnisse:
        zeichen = "ok    " if e.richtig else "FALSCH"
        ist = f"{e.erkennung.gegenstand} ({e.erkennung.kategorie})" if e.erkennung else e.fehler
        print(f"{zeichen} {e.fall.datei}: {ist}")

    verbrauch = [e.verbrauch for e in bericht.ergebnisse]
    print(f"\nModell:               {bericht.modell_id}")
    print(f"Richtig:              {bericht.richtig} von {len(bericht.ergebnisse)}")
    print(f"Gefahrgut übersehen:  {len(bericht.uebersehen)}")
    print(
        f"Tokens rein/raus:     {sum(v.input_tokens for v in verbrauch)}"
        f" / {sum(v.output_tokens for v in verbrauch)}"
    )
    print(f"Antwortzeit (Median): {median(v.millisekunden for v in verbrauch):.0f} ms")

    preis_input, preis_output = os.environ.get("PREIS_INPUT"), os.environ.get("PREIS_OUTPUT")
    if preis_input and preis_output:
        kosten = bericht.kosten(float(preis_input), float(preis_output))
        print(f"Kosten dieses Laufs:  {kosten:.4f} $")
    print(f"Gespeichert:          {ziel}")
