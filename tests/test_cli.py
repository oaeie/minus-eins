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
