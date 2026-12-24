import json
from typing import Any

import pytest
from builders import OTHER, OWNER, analysis
from fakes import FakeS3

from minus_eins.api import AnalysisStatus
from minus_eins.backend.http_api import Api, handle
from minus_eins.backend.jobs import MemoryJobStore, new_job
from minus_eins.backend.limits import PHOTO_MAX_BYTES, REQUEST_MAX_BYTES
from minus_eins.backend.photos import PhotoBucket
from minus_eins.check import Status

UPLOAD = "0123456789abcdef0123456789abcdef"


class Setup:
    def __init__(self) -> None:
        self.jobs = MemoryJobStore()
        self.s3 = FakeS3()
        self.started: list[tuple[str, str]] = []
        self.api = Api(
            jobs=self.jobs,
            photos=PhotoBucket(self.s3, "fotos"),
            start_analysis=lambda owner, job_id: self.started.append((owner, job_id)),
        )

    def call(
        self, route: str, body: object = None, *, owner: str | None = OWNER, **extra: Any
    ) -> dict[str, Any]:
        event: dict[str, Any] = {"routeKey": route, "requestContext": {}, **extra}
        if owner is not None:
            event["requestContext"]["authorizer"] = {"jwt": {"claims": {"sub": owner}}}
        if body is not None:
            event["body"] = body if isinstance(body, str) else json.dumps(body)
        return handle(self.api, event)

    def done_job(self, status: Status, owner: str = OWNER) -> str:
        job = new_job(owner, "f" * 32, upload_id=None, description="Stuhl")
        self.jobs.create(job)
        self.jobs.finish(owner, job.id, analysis(job.id, status))
        return job.id


@pytest.fixture
def s() -> Setup:
    return Setup()


def body(response: dict[str, Any]) -> Any:
    return json.loads(response["body"]) if response["body"] else None


# --- Who is calling ----------------------------------------------------------------------------


@pytest.mark.parametrize("owner", [None, "", "../../etc", "x" * 200, "a b"])
def test_without_a_checked_caller_nothing_is_answered(s, owner):
    response = s.call("POST /api/upload-target", owner=owner)
    assert (response["statusCode"], body(response)["code"]) == (401, "unauthorized")
    assert s.s3.presigned == []


def test_unknown_route_is_not_found(s):
    assert s.call("DELETE /api/analysis/{id}")["statusCode"] == 404


def test_answers_are_never_cached(s):
    assert s.call("POST /api/upload-target")["headers"]["cache-control"] == "no-store"


# --- Upload target -----------------------------------------------------------------------------


def test_upload_target_puts_the_photo_under_the_callers_folder(s):
    response = s.call("POST /api/upload-target")
    target = body(response)
    assert response["statusCode"] == 200
    assert len(target["upload_id"]) == 32
    request = s.s3.presigned[0]
    assert request["Key"] == f"uploads/{OWNER}/{target['upload_id']}.jpg"
    # S3 itself refuses another type or a larger file.
    assert {"Content-Type": "image/jpeg"} in request["Conditions"]
    assert ["content-length-range", 1, PHOTO_MAX_BYTES] in request["Conditions"]
    assert target["fields"]["Content-Type"] == "image/jpeg"


# --- Start -------------------------------------------------------------------------------------


def test_start_with_photo_stores_a_pending_job_and_starts_the_analysis(s):
    response = s.call("POST /api/analysis", {"upload_id": UPLOAD})
    job_id = body(response)["id"]
    assert response["statusCode"] == 202
    assert s.started == [(OWNER, job_id)]
    job = s.jobs.get(OWNER, job_id)
    assert job is not None
    assert (job.status, job.upload_id) == (AnalysisStatus.PENDING, UPLOAD)


def test_start_with_description(s):
    response = s.call("POST /api/analysis", {"description": "  alter Toaster  "})
    job = s.jobs.get(OWNER, body(response)["id"])
    assert job is not None and job.description == "alter Toaster"


@pytest.mark.parametrize(
    "request_body",
    [
        {},
        {"upload_id": UPLOAD, "description": "Toaster"},
        {"upload_id": "../fremd/foto"},
        {"upload_id": UPLOAD.upper()},
        {"description": "x"},
        {"description": "x" * 201},
        "kein json",
    ],
)
def test_invalid_start_is_refused_and_starts_nothing(s, request_body):
    response = s.call("POST /api/analysis", request_body)
    assert (response["statusCode"], body(response)["code"]) == (400, "invalid_request")
    assert s.started == [] and s.jobs.jobs == {}


def test_oversized_or_binary_body_is_refused(s):
    big = s.call("POST /api/analysis", "x" * (REQUEST_MAX_BYTES + 1))
    binary = s.call("POST /api/analysis", "e30=", isBase64Encoded=True)
    assert big["statusCode"] == binary["statusCode"] == 413
    assert s.started == []


# --- State -------------------------------------------------------------------------------------


def test_state_of_own_job_shows_no_internal_fields(s):
    job_id = body(s.call("POST /api/analysis", {"description": "alter Toaster"}))["id"]
    response = s.call("GET /api/analysis/{id}", pathParameters={"id": job_id})
    state = body(response)
    assert response["statusCode"] == 200
    assert state["status"] == "pending" and state["retry_after_ms"] >= 100
    assert not {"owner", "description", "upload_id", "approved"} & state.keys()


def test_job_of_another_user_is_not_found(s):
    """IDOR: the id alone is not enough, the job must belong to the caller."""
    job_id = body(s.call("POST /api/analysis", {"description": "Toaster"}, owner=OTHER))["id"]
    response = s.call("GET /api/analysis/{id}", pathParameters={"id": job_id})
    assert (response["statusCode"], body(response)["code"]) == (404, "not_found")


@pytest.mark.parametrize("job_id", ["", "abc", "../x", None, "F" * 32])
def test_malformed_id_answers_like_an_unknown_one(s, job_id):
    response = s.call("GET /api/analysis/{id}", pathParameters={"id": job_id})
    assert response["statusCode"] == 404


# --- Decision ----------------------------------------------------------------------------------


@pytest.mark.parametrize("status", [Status.APPROVAL_POSSIBLE, Status.CONFIRMATION_NEEDED])
def test_approval_where_check_allowed_it(s, status):
    job_id = s.done_job(status)
    response = s.call("POST /api/decision", {"id": job_id, "approved": True})
    assert response["statusCode"] == 204
    assert s.jobs.get(OWNER, job_id).approved is True  # type: ignore[union-attr]


@pytest.mark.parametrize("status", [Status.REFERRAL, Status.NEW_PHOTO])
def test_approval_of_a_referral_is_refused_whatever_the_app_sends(s, status):
    job_id = s.done_job(status)
    response = s.call("POST /api/decision", {"id": job_id, "approved": True})
    assert (response["statusCode"], body(response)["code"]) == (409, "not_approvable")
    assert s.jobs.get(OWNER, job_id).approved is None  # type: ignore[union-attr]


def test_discard_is_always_possible(s):
    job_id = s.done_job(Status.REFERRAL)
    assert s.call("POST /api/decision", {"id": job_id, "approved": False})["statusCode"] == 204


def test_same_decision_twice_is_fine_a_changed_one_is_not(s):
    job_id = s.done_job(Status.APPROVAL_POSSIBLE)
    first = s.call("POST /api/decision", {"id": job_id, "approved": True})
    again = s.call("POST /api/decision", {"id": job_id, "approved": True})
    changed = s.call("POST /api/decision", {"id": job_id, "approved": False})
    assert (first["statusCode"], again["statusCode"]) == (204, 204)
    assert (changed["statusCode"], body(changed)["code"]) == (409, "already_decided")


def test_decision_on_a_pending_job_is_refused(s):
    job_id = body(s.call("POST /api/analysis", {"description": "Toaster"}))["id"]
    response = s.call("POST /api/decision", {"id": job_id, "approved": False})
    assert (response["statusCode"], body(response)["code"]) == (409, "not_done")


def test_decision_on_a_job_of_another_user_is_not_found(s):
    job_id = s.done_job(Status.APPROVAL_POSSIBLE, owner=OTHER)
    response = s.call("POST /api/decision", {"id": job_id, "approved": True})
    assert response["statusCode"] == 404
    assert s.jobs.get(OTHER, job_id).approved is None  # type: ignore[union-attr]
