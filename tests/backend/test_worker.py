import json
from io import BytesIO

import pytest
from botocore.exceptions import ReadTimeoutError
from builders import OWNER, recognition
from fakes import FakeS3, client_error
from PIL import Image

from minus_eins.api import AnalysisStatus
from minus_eins.backend import telemetry
from minus_eins.backend.jobs import Conflict, MemoryJobStore, new_job
from minus_eins.backend.photos import PhotoBucket, PhotoMissing, photo_key
from minus_eins.backend.worker import GuideOutdated, Proposed, Worker, run
from minus_eins.check import Status
from minus_eins.models import Action, Citation, DisposalRoute, Proposal, Recognition, Usage
from minus_eins.recognize import RecognitionFailed
from minus_eins.rules import RuleHit
from minus_eins.waste_guide import WasteEntry, lookup

UPLOAD = "0123456789abcdef0123456789abcdef"
JOB = "a" * 32
GUIDE = lookup(
    [WasteEntry(waste_type="Möbel", disposal="Sperrmüllabholung", as_of="2026-12-23")]  # type: ignore[arg-type]
)


def jpeg_with_gps() -> bytes:
    exif = Image.Exif()
    exif[0x8825] = {2: (50.0, 13.0, 0.0)}  # GPSInfo
    buffer = BytesIO()
    Image.new("RGB", (40, 30), "white").save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


class Recognizer:
    def __init__(self, result: Recognition | Exception | None = None) -> None:
        self.result = result or recognition()
        self.photos: list[bytes] = []
        self.descriptions: list[str] = []

    def _answer(self) -> tuple[Recognition, Usage]:
        if isinstance(self.result, Exception):
            raise self.result
        return self.result, Usage(input_tokens=1000, output_tokens=50, milliseconds=900)

    def photo(self, jpeg: bytes) -> tuple[Recognition, Usage]:
        self.photos.append(jpeg)
        return self._answer()

    def description(self, text: str) -> tuple[Recognition, Usage]:
        self.descriptions.append(text)
        return self._answer()


def bulky(hits: list[str]) -> Proposed:
    proposal = Proposal(
        action=Action.DISPOSE,
        disposal_route=DisposalRoute.BULKY_WASTE_COLLECTION,
        citation=Citation(waste_type="Möbel", disposal="Sperrmüllabholung", source="abc"),
        reasoning="Sperrmüll.",
    )
    found = [RuleHit(document_id=f"d-{t}", waste_type=t, disposal="x", score=0.8) for t in hits]
    return Proposed(
        proposal=proposal, hits=found, usage=Usage(input_tokens=2000, output_tokens=100)
    )


class Setup:
    def __init__(self, *, upload: bool = True) -> None:
        self.jobs = MemoryJobStore()
        self.s3 = FakeS3()
        self.recognizer = Recognizer()
        self.proposed = bulky(["Möbel"])
        self.guide_error: Exception | None = None
        self.worker = Worker(
            jobs=self.jobs,
            photos=PhotoBucket(self.s3, "fotos"),
            recognizer=self.recognizer,
            propose=lambda _: self.proposed,
            guide=self._guide,
            prices=(0.3, 2.5),
        )
        job = new_job(
            OWNER,
            JOB,
            upload_id=UPLOAD if upload else None,
            description=None if upload else "alter Holzstuhl",
        )
        self.jobs.create(job)
        if upload:
            self.s3.objects[photo_key(OWNER, UPLOAD)] = jpeg_with_gps()

    def _guide(self):
        if self.guide_error:
            raise self.guide_error
        return GUIDE

    def run(self) -> None:
        run(self.worker, {"owner": OWNER, "id": JOB})

    @property
    def job(self):
        job = self.jobs.get(OWNER, JOB)
        assert job is not None
        return job


@pytest.fixture
def s() -> Setup:
    return Setup()


def test_photo_is_checked_stored_and_deleted(s):
    s.run()
    assert s.job.status == AnalysisStatus.DONE
    assert s.job.analysis.check.status == Status.APPROVAL_POSSIBLE  # type: ignore[union-attr]
    assert s.s3.deleted == [photo_key(OWNER, UPLOAD)]


def test_metadata_is_removed_again_before_the_model_sees_the_photo(s):
    s.run()
    with Image.open(BytesIO(s.recognizer.photos[0])) as sent:
        assert not sent.getexif()


def test_description_goes_to_the_model_as_text(monkeypatch):
    s = Setup(upload=False)
    s.run()
    assert s.recognizer.descriptions == ["alter Holzstuhl"]
    assert s.job.status == AnalysisStatus.DONE


def test_citation_that_search_did_not_return_ends_as_referral(s):
    s.proposed = bulky(["Laub"])
    s.run()
    assert s.job.analysis.check.rule == "citation_not_retrieved"  # type: ignore[union-attr]


def test_a_finished_job_is_not_analysed_again():
    """Lambda may deliver an asynchronous event twice; the model must run once."""
    s = Setup(upload=False)
    s.run()
    s.run()
    assert s.recognizer.descriptions == ["alter Holzstuhl"]


@pytest.mark.parametrize("event", [{}, {"owner": OWNER}, {"owner": OWNER, "id": "../x"}])
def test_malformed_event_does_nothing(s, event):
    run(s.worker, event)
    assert s.job.status == AnalysisStatus.PENDING


@pytest.mark.parametrize(
    ("error", "code", "retryable"),
    [
        (RecognitionFailed("ungültig"), "recognition_failed", True),
        (client_error("ThrottlingException"), "model_busy", True),
        (ReadTimeoutError(endpoint_url="https://bedrock.invalid"), "model_busy", True),
        (client_error("AccessDeniedException"), "internal", False),
        (RuntimeError("Fehler im Code"), "internal", False),
    ],
)
def test_errors_end_the_job_with_a_code_the_app_understands(s, error, code, retryable):
    s.recognizer.result = error
    s.run()
    assert s.job.status == AnalysisStatus.FAILED
    assert (s.job.error.code, s.job.error.retryable) == (code, retryable)  # type: ignore[union-attr]


def test_missing_photo(s):
    s.s3.objects.clear()
    s.run()
    assert s.job.error.code == "photo_missing"  # type: ignore[union-attr]


def test_unreadable_photo_is_deleted_all_the_same(s):
    s.s3.objects[photo_key(OWNER, UPLOAD)] = b"kein Bild"
    s.run()
    assert s.job.error.code == "photo_unreadable"  # type: ignore[union-attr]
    assert s.s3.deleted == [photo_key(OWNER, UPLOAD)]


def test_outdated_guide_stops_before_the_model_is_called(s):
    s.guide_error = GuideOutdated("alt")
    s.run()
    assert s.job.error.code == "guide_outdated"  # type: ignore[union-attr]
    assert s.recognizer.photos == []


def test_result_of_a_faster_delivery_stands(s, monkeypatch):
    def already_done(*args, **kwargs):
        raise Conflict(JOB)

    monkeypatch.setattr(s.jobs, "finish", already_done)
    s.run()  # no exception


def test_log_line_has_metrics_and_nothing_personal(s, capsys):
    s.recognizer.result = recognition(item="Omas Erbstück mit Namen Müller")
    s.run()
    out = capsys.readouterr().out
    line = json.loads(out.strip().splitlines()[-1])
    assert line["Outcome"] == "approval_possible"
    assert (line["InputTokens"], line["OutputTokens"]) == (3000, 150)
    assert line["CostUsd"] == pytest.approx((3000 * 0.3 + 150 * 2.5) / 1e6)
    assert "Müller" not in out and OWNER not in out and JOB not in out
    directive = line["_aws"]["CloudWatchMetrics"][0]
    # The cost alarm (infra/stack.py) watches exactly this: namespace, dimension, value.
    assert directive["Namespace"] == telemetry.NAMESPACE
    assert ["Function"] in directive["Dimensions"]
    assert line["Function"] == telemetry.ANALYSIS


def test_failure_log_names_the_error_type_not_the_message(s, capsys):
    s.recognizer.result = RuntimeError("geheimer Text aus der Antwort")
    s.run()
    out = capsys.readouterr().out
    assert "RuntimeError" in out and "geheimer" not in out


def test_photo_larger_than_allowed_is_refused(s, monkeypatch):
    monkeypatch.setattr("minus_eins.backend.photos.PHOTO_MAX_BYTES", 10)
    with pytest.raises(PhotoMissing):
        s.worker.photos.take(OWNER, UPLOAD)
    assert s.s3.deleted == [photo_key(OWNER, UPLOAD)]
