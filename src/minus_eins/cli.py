"""Command line: `minus-eins recognize <photo>`, `evaluate`, `evaluate-search`,
`fetch-waste-guide`, `documents`, `schema`.

Output is German, because the app is for German users.
"""

import argparse
import os
import sys
from datetime import date, datetime
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv

from minus_eins import documents, rules, search_eval, waste_guide
from minus_eins.api import write_schema
from minus_eins.aws_errors import BUSY_ERRORS
from minus_eins.backend import brake
from minus_eins.evaluate import Report, evaluate, load_cases
from minus_eins.image import PhotoUnreadable, prepare_photo
from minus_eins.recognize import PROMPT_VERSION, RecognitionFailed, recognize

TESTSET = Path("testset")
RESULTS = Path("results")
DATA = Path("data")

# Errors that concern one photo or a busy moment: recorded per case, the run goes on.
# Everything else ends the run, because every case would fail the same way: no rights, no
# credentials, or a ValidationException (wrong model ID, rejected schema).
PER_CASE_ERRORS = BUSY_ERRORS
APP_SCHEMA = Path("app/src/api/schema.json")


def main() -> None:
    load_dotenv(Path(".env"))
    parser = argparse.ArgumentParser(prog="minus-eins")
    commands = parser.add_subparsers(dest="command", required=True)
    photo = commands.add_parser("recognize", help="ein Foto erkennen (ruft Bedrock auf)")
    photo.add_argument("path", type=Path)
    commands.add_parser("evaluate", help="ganzes Testset auswerten (ruft Bedrock auf)")
    commands.add_parser(
        "evaluate-search", help="Suchfälle gegen die Knowledge Base (ruft Bedrock auf)"
    )
    guide = commands.add_parser("fetch-waste-guide", help="Abfall-ABC der Stadt laden, nach data/")
    guide.add_argument(
        "--accept-removals",
        action="store_true",
        help="auch speichern, wenn Einträge weggefallen sind",
    )
    commands.add_parser("documents", help="ein Dokument pro Eintrag, nach data/documents/")
    commands.add_parser("schema", help="API-Schema für die App schreiben")
    commands.add_parser(
        "release-brake", help="Kostenbremse lösen und Alarme wieder scharf schalten (AWS)"
    )
    args = parser.parse_args()

    try:
        if args.command == "recognize":
            _recognize(args.path)
        elif args.command == "fetch-waste-guide":
            _fetch_waste_guide(args.accept_removals)
        elif args.command == "documents":
            _documents()
        elif args.command == "evaluate-search":
            _evaluate_search()
        elif args.command == "release-brake":
            _release_brake()
        elif args.command == "schema":
            write_schema(APP_SCHEMA)
            print(f"Geschrieben: {APP_SCHEMA}. Danach in app/: npm run types")
        else:
            _evaluate()
    except FileNotFoundError as error:
        sys.exit(f"Datei nicht gefunden: {error.filename}")
    except PhotoUnreadable as error:
        sys.exit(f"Foto nicht lesbar ({error}). Bitte ein JPEG- oder HEIC-Foto vom Handy.")
    except RecognitionFailed as error:
        sys.exit(f"Keine gültige Antwort vom Modell: {error}")
    except (BotoCoreError, ClientError) as error:
        sys.exit(f"AWS-Fehler: {error}\nProfil, Region und Rechte prüfen (README).")


def _release_brake() -> None:
    region = os.environ.get("AWS_REGION")
    if not region:
        sys.exit("AWS_REGION fehlt in .env.")
    account = boto3.client("sts", region_name=region).get_caller_identity()["Account"]
    done = brake.release(
        boto3.client("lambda", region_name=region),
        # Budgets is a global service with its endpoint in us-east-1.
        boto3.client("budgets", region_name="us-east-1"),
        boto3.client("cloudwatch", region_name=region),
        account,
        # Same value the stack was deployed with: set back instead of removed.
        reserved=int(os.environ["RESERVED_CONCURRENCY"])
        if os.environ.get("RESERVED_CONCURRENCY")
        else None,
    )
    print("\n".join(done.lines))


def _fetch_waste_guide(accept_removals: bool = False) -> None:
    entries = waste_guide.fetch(waste_guide.SOURCE, date.today())
    if not entries:
        sys.exit("Keine Einträge gefunden. Hat sich der Aufbau der Seite geändert?")
    target = DATA / "waste-guide.csv"
    fresh = target.with_name("waste-guide.new.csv")
    if target.exists():
        changes = waste_guide.compare(waste_guide.load_csv(target), entries)
        print(changes.summary())
        # A rule that silently disappears would turn a safe answer into a referral at best,
        # or let the model cite from memory. So a removal needs a person to look first.
        if changes.removed and not accept_removals:
            waste_guide.write_csv(entries, fresh)
            sys.exit(
                f"Nicht übernommen, weil Einträge fehlen. Neuer Stand zum Ansehen: {fresh}\n"
                "Passt alles: noch einmal mit --accept-removals."
            )
        target.replace(target.with_name("waste-guide.previous.csv"))
    waste_guide.write_csv(entries, target)
    fresh.unlink(missing_ok=True)
    print(f"{len(entries)} Einträge gespeichert: {target}")


def _documents() -> None:
    entries = documents.load_entries(DATA / "waste-guide.csv")
    try:
        waste_guide.ensure_current(entries, date.today())
    except ValueError as error:
        sys.exit(str(error))
    target = DATA / "documents"
    count = documents.write_documents(entries, target, source=waste_guide.SOURCE)
    print(f"{count} Dokumente mit Metadaten gespeichert: {target}/")


def _connect():
    model_id = os.environ.get("MODEL_ID")
    region = os.environ.get("AWS_REGION")
    if not model_id or not region:
        sys.exit("MODEL_ID oder AWS_REGION fehlt (früher MODELL_ID). Zuerst: cp .env.example .env")
    # "standard" retries throttling with backoff, so a busy minute does not cost a case.
    config = Config(retries={"mode": "standard", "max_attempts": 4})
    return boto3.client("bedrock-runtime", region_name=region, config=config), model_id


def _recognize_case(client, model_id: str, jpeg: bytes):
    try:
        return recognize(client, model_id, jpeg)
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") not in PER_CASE_ERRORS:
            raise
        raise RecognitionFailed(f"AWS-Fehler: {error}") from error


def _recognize(path: Path) -> None:
    jpeg = prepare_photo(path)
    client, model_id = _connect()
    recognition, usage = recognize(client, model_id, jpeg)
    print(recognition.model_dump_json(indent=2))
    print(
        f"{usage.input_tokens} + {usage.output_tokens} Tokens, {usage.milliseconds} ms",
        file=sys.stderr,
    )


def _evaluate() -> None:
    cases = load_cases(TESTSET / "cases.csv")
    if not cases:
        sys.exit("testset/cases.csv ist leer. Format: testset/example.csv")
    # Read all photos first, so a missing photo does not cost half a run.
    photos = {c.file: prepare_photo(TESTSET / "photos" / c.file) for c in cases}

    client, model_id = _connect()
    report = evaluate(
        cases,
        model_id,
        lambda file: _recognize_case(client, model_id, photos[file]),
        prompt_version=PROMPT_VERSION,
    )

    RESULTS.mkdir(exist_ok=True)
    target = RESULTS / f"{datetime.now():%Y-%m-%d_%H%M%S}.json"
    target.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    _print_report(report, target)


# Candidates for the score threshold below which the app refers (stage 2, to be decided).
SCORE_THRESHOLDS = [0.0, 0.3, 0.4, 0.5, 0.6, 0.7]


def _evaluate_search() -> None:
    cases = search_eval.load_search_cases(TESTSET / "search-cases.csv")
    if not cases:
        sys.exit("testset/search-cases.csv ist leer. Format: testset/search-cases-example.csv")
    knowledge_base_id = os.environ.get("KNOWLEDGE_BASE_ID")
    region = os.environ.get("AWS_REGION")
    if not knowledge_base_id or not region:
        sys.exit("KNOWLEDGE_BASE_ID oder AWS_REGION fehlt in .env.")
    config = Config(retries={"mode": "standard", "max_attempts": 4})
    client = boto3.client("bedrock-agent-runtime", region_name=region, config=config)

    def search(query: str) -> list[search_eval.Hit]:
        found = rules.find_rules(client, knowledge_base_id, query)
        return [search_eval.Hit(waste_type=h.waste_type, score=h.score) for h in found]

    report = search_eval.evaluate_search(cases, search)
    RESULTS.mkdir(exist_ok=True)
    target = RESULTS / f"search_{datetime.now():%Y-%m-%d_%H%M%S}.json"
    target.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    _print_search_report(report, target)


def _print_search_report(report: search_eval.SearchReport, target: Path) -> None:
    for r in report.results:
        if r.case.negative:
            mark = "ok    " if r.rejected else "FALSCH"
            print(f"{mark} {r.case.query}: keine Regel erwartet")
        else:
            mark = "ok    " if r.rank else "FALSCH"
            print(f"{mark} {r.case.query}: Rang {r.rank or '–'}")
    positives, negatives = len(report.positives), len(report.negatives)
    print(f"\nRichtig unter den ersten {report.k}: {report.correct} von {positives}")
    print(f"MRR:                    {report.mrr:.2f}")
    print("\nSchwelle  Treffer  Negativ abgelehnt")
    for row in search_eval.thresholds(report, SCORE_THRESHOLDS):
        print(
            f"{row.min_score:8.2f}  {row.correct:>3} von {positives}"
            f"  {row.rejected_negatives:>3} von {negatives}"
        )
    print(f"Gespeichert:            {target}")


def _print_report(report: Report, target: Path) -> None:
    for r in report.results:
        mark = "ok    " if r.correct else "FALSCH"
        actual = f"{r.recognition.item} ({r.recognition.category})" if r.recognition else r.error
        print(f"{mark} {r.case.file}: {actual}")

    usage = [r.usage for r in report.results]
    total = len(report.results)
    print(f"\nModell / Prompt:      {report.model_id} / {report.prompt_version}")
    print(f"Gefahrgut übersehen:  {len(report.missed)}")
    print(f"Richtig:              {report.correct} von {total}")
    print(f"  Name richtig:       {report.count('name_ok')} von {total}")
    print(f"  Kategorie richtig:  {report.count('category_ok')} von {total}")
    print(f"  Akku richtig:       {report.count('battery_ok')} von {total}")
    print(f"  Fehlalarm:          {report.count('false_alarm')}")
    if report.unclear:
        asked = sum(r.asks_back for r in report.unclear)
        print(f"Unklar → Rückfrage:   {asked} von {len(report.unclear)}")
    print(f"Unsicher (neues Foto): {report.count('uncertain')}")
    print(f"Mehrere Gegenstände:  {report.count('multiple')}")
    print(f"Ohne gültige Antwort: {sum(r.recognition is None for r in report.results)}")
    print(
        f"Tokens rein/raus:     {sum(u.input_tokens for u in usage)}"
        f" / {sum(u.output_tokens for u in usage)}"
    )
    ms = report.median_milliseconds
    print(f"Antwortzeit (Median): {f'{ms:.0f} ms' if ms is not None else '–'}")

    price_input, price_output = os.environ.get("PRICE_INPUT"), os.environ.get("PRICE_OUTPUT")
    if price_input and price_output:
        cost = report.cost(float(price_input), float(price_output))
        print(f"Kosten dieses Laufs:  {cost:.4f} $")
    print(f"Gespeichert:          {target}")
