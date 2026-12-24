"""The command line glue: what it does before spending money, and how it reports."""

import os
import sys
from pathlib import Path

import boto3
import pytest
from botocore.exceptions import ClientError

from minus_eins import cli
from minus_eins.evaluate import Case, Report, Result
from minus_eins.models import Category, Condition, Confidence, Recognition, Usage
from minus_eins.recognize import RecognitionFailed


@pytest.fixture(autouse=True)
def in_empty_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Never read the real .env or the real test set."""
    monkeypatch.chdir(tmp_path)
    for name in ["MODEL_ID", "AWS_REGION", "PRICE_INPUT", "PRICE_OUTPUT"]:
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def test_aws_is_blocked_in_every_test():
    with pytest.raises(pytest.fail.Exception, match="AWS"):
        boto3.client("bedrock-runtime")


def test_aws_is_blocked_even_through_botocore():
    import botocore.session

    client = botocore.session.get_session().create_client(
        "sts", region_name="eu-central-1", aws_access_key_id="x", aws_secret_access_key="y"
    )
    with pytest.raises(pytest.fail.Exception, match="AWS"):
        client.get_caller_identity()


def test_evaluate_with_missing_photo_stops_before_connecting(monkeypatch, in_empty_folder):
    (in_empty_folder / "testset").mkdir()
    (in_empty_folder / "testset" / "cases.csv").write_text(
        "file;names;category;has_battery\nfehlt.jpg;Toaster;electrical_device;no\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(cli, "_connect", lambda: pytest.fail("verbunden trotz fehlendem Foto"))
    with pytest.raises(FileNotFoundError):
        cli._evaluate()


@pytest.mark.parametrize("missing", ["MODEL_ID", "AWS_REGION"])
def test_connect_needs_model_and_region_from_env(monkeypatch, missing):
    monkeypatch.setenv("MODEL_ID", "model")
    monkeypatch.setenv("AWS_REGION", "region")
    monkeypatch.delenv(missing)
    with pytest.raises(SystemExit, match="MODEL_ID oder AWS_REGION"):
        cli._connect()


def client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "x"}}, "Converse")


def test_throttling_fails_only_this_case(monkeypatch):
    def throttled(*args):
        raise client_error("ThrottlingException")

    monkeypatch.setattr(cli, "recognize", throttled)
    with pytest.raises(RecognitionFailed, match="ThrottlingException"):
        cli._recognize_case(None, "model", b"jpeg")


def test_missing_rights_end_the_run(monkeypatch):
    def denied(*args):
        raise client_error("AccessDeniedException")

    monkeypatch.setattr(cli, "recognize", denied)
    with pytest.raises(ClientError):
        cli._recognize_case(None, "model", b"jpeg")


def test_main_reports_missing_file_in_german(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["minus-eins", "recognize", "nicht-da.jpg"])
    with pytest.raises(SystemExit, match="Datei nicht gefunden"):
        cli.main()


def report(*recognitions: Recognition | None) -> Report:
    case = Case(
        file="a.jpg", names=["Toaster"], category=Category.ELECTRICAL_DEVICE, has_battery=False
    )
    return Report(
        model_id="model",
        prompt_version="abc123",
        results=[
            Result(
                case=case,
                recognition=r,
                usage=Usage(input_tokens=1000, output_tokens=100, milliseconds=700),
                error="" if r else "kaputt",
            )
            for r in recognitions
        ],
    )


TOASTER = Recognition(
    item="Toaster",
    category=Category.ELECTRICAL_DEVICE,
    condition=Condition.USED,
    has_battery=False,
    confidence=Confidence.HIGH,
)


def test_report_shows_parts_and_cost_only_with_both_prices(monkeypatch, capsys):
    monkeypatch.setenv("PRICE_INPUT", "1.0")
    cli._print_report(report(TOASTER, None), Path("results/x.json"))
    out = capsys.readouterr().out
    assert "model / abc123" in out
    assert "Richtig:              1 von 2" in out
    assert "Ohne gültige Antwort: 1" in out
    assert "FALSCH a.jpg: kaputt" in out
    assert "Kosten" not in out

    monkeypatch.setenv("PRICE_OUTPUT", "10.0")
    cli._print_report(report(TOASTER), Path("results/x.json"))
    assert "Kosten dieses Laufs:  0.0020 $" in capsys.readouterr().out


def test_report_without_any_answer_has_no_median(capsys):
    cli._print_report(report(None), Path("results/x.json"))
    assert "Antwortzeit (Median): –" in capsys.readouterr().out


def test_validation_error_ends_the_run(monkeypatch):
    """A wrong model ID or a rejected schema would fail all cases the same way."""

    def invalid(*args):
        raise client_error("ValidationException")

    monkeypatch.setattr(cli, "recognize", invalid)
    with pytest.raises(ClientError):
        cli._recognize_case(None, "model", b"jpeg")


def test_only_the_env_file_of_the_working_folder_is_read(monkeypatch, in_empty_folder):
    """find_dotenv would climb up to a parent folder and load the real .env of the repo."""
    (in_empty_folder / ".env").write_text("MODEL_ID=from-parent\n", encoding="utf-8")
    child = in_empty_folder / "child"
    child.mkdir()
    monkeypatch.chdir(child)
    monkeypatch.setattr(sys, "argv", ["minus-eins", "schema"])
    monkeypatch.setattr(cli, "write_schema", lambda path: None)
    cli.main()
    assert "MODEL_ID" not in os.environ


def test_unreadable_photo_ends_with_a_clear_message(monkeypatch, in_empty_folder):
    (in_empty_folder / "kaputt.jpg").write_bytes(b"no image")
    monkeypatch.setattr(sys, "argv", ["minus-eins", "recognize", "kaputt.jpg"])
    with pytest.raises(SystemExit, match="Foto nicht lesbar"):
        cli.main()


# --- fetch-waste-guide: a reload shows what changes and keeps removed rules safe ---------------


def _fetched(monkeypatch: pytest.MonkeyPatch, *waste_types: str) -> None:
    from datetime import date as day

    from minus_eins.waste_guide import WasteEntry

    entries = [
        WasteEntry(waste_type=t, disposal="Wertstoffhof", as_of=day(2026, 12, 24))
        for t in waste_types
    ]
    monkeypatch.setattr(cli.waste_guide, "fetch", lambda url, as_of: entries)


def _stored(folder: Path, *waste_types: str) -> Path:
    from datetime import date as day

    from minus_eins.waste_guide import WasteEntry, write_csv

    target = folder / "data" / "waste-guide.csv"
    write_csv(
        [
            WasteEntry(waste_type=t, disposal="Wertstoffhof", as_of=day(2026, 1, 1))
            for t in waste_types
        ],
        target,
    )
    return target


def _types(path: Path) -> list[str]:
    from minus_eins.waste_guide import load_csv

    return [e.waste_type for e in load_csv(path)]


def test_first_download_is_stored(monkeypatch, in_empty_folder, capsys):
    _fetched(monkeypatch, "Akku", "Laub")
    monkeypatch.setattr(sys, "argv", ["minus-eins", "fetch-waste-guide"])
    cli.main()
    assert _types(in_empty_folder / "data" / "waste-guide.csv") == ["Akku", "Laub"]
    assert "2 Einträge" in capsys.readouterr().out


def test_reload_with_new_entries_shows_them_and_keeps_the_old_copy(
    monkeypatch, in_empty_folder, capsys
):
    target = _stored(in_empty_folder, "Akku")
    _fetched(monkeypatch, "Akku", "Laub")
    monkeypatch.setattr(sys, "argv", ["minus-eins", "fetch-waste-guide"])
    cli.main()
    assert "Neu (1): Laub" in capsys.readouterr().out
    assert _types(target) == ["Akku", "Laub"]
    assert _types(target.with_name("waste-guide.previous.csv")) == ["Akku"]


def test_reload_that_removes_a_rule_stops_without_replacing(monkeypatch, in_empty_folder, capsys):
    target = _stored(in_empty_folder, "Akku", "Laub")
    _fetched(monkeypatch, "Laub")
    monkeypatch.setattr(sys, "argv", ["minus-eins", "fetch-waste-guide"])
    with pytest.raises(SystemExit) as stop:
        cli.main()
    assert "--accept-removals" in str(stop.value)
    assert "Entfernt (1): Akku" in capsys.readouterr().out
    assert _types(target) == ["Akku", "Laub"]  # unchanged
    assert _types(target.with_name("waste-guide.new.csv")) == ["Laub"]  # for a look


def test_removals_go_through_only_when_accepted(monkeypatch, in_empty_folder):
    target = _stored(in_empty_folder, "Akku", "Laub")
    _fetched(monkeypatch, "Laub")
    monkeypatch.setattr(sys, "argv", ["minus-eins", "fetch-waste-guide", "--accept-removals"])
    cli.main()
    assert _types(target) == ["Laub"]
    assert not target.with_name("waste-guide.new.csv").exists()


def test_search_report_shows_thresholds(capsys, tmp_path):
    from minus_eins.search_eval import Hit, SearchCase, evaluate_search

    cases = [
        SearchCase(query="Toaster", expected=["Elektro"]),
        SearchCase(query="Uran", expected=[]),
    ]
    answers = {
        "Toaster": [Hit(waste_type="Elektro", score=0.8)],
        "Uran": [Hit(waste_type="X", score=0.35)],
    }
    report = evaluate_search(cases, lambda q: answers[q])
    cli._print_search_report(report, tmp_path / "r.json")
    out = capsys.readouterr().out
    assert "Richtig unter den ersten 5: 1 von 1" in out
    assert "    0.00    1 von 1    0 von 1" in out
    assert "    0.40    1 von 1    1 von 1" in out


def test_evaluate_search_needs_the_knowledge_base_id(monkeypatch, in_empty_folder):
    (in_empty_folder / "testset").mkdir()
    (in_empty_folder / "testset" / "search-cases.csv").write_text(
        "query;expected\nToaster;Elektro\n"
    )
    monkeypatch.setenv("AWS_REGION", "eu-central-1")
    monkeypatch.delenv("KNOWLEDGE_BASE_ID", raising=False)
    monkeypatch.setattr(sys, "argv", ["minus-eins", "evaluate-search"])
    with pytest.raises(SystemExit, match="KNOWLEDGE_BASE_ID"):
        cli.main()
