"""The API Lambda: answers the app at once, the analysis runs in another Lambda.

Event and response are the payload format 2.0 of an HTTP API. The caller is the `sub` claim
that the JWT authorizer of API Gateway has checked already; without it, nothing is answered.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from minus_eins.api import AnalysisRequest, AnalysisStarted, AnalysisStatus, Decision
from minus_eins.backend.jobs import Conflict, JobStore, new_job
from minus_eins.backend.limits import REQUEST_MAX_BYTES
from minus_eins.backend.photos import PhotoBucket, is_id, new_id
from minus_eins.check import Status

# Cognito `sub` is a UUID. Anything else in the claim is no caller we know.
_OWNER = re.compile(r"[0-9a-fA-F-]{8,64}")
# Approval only where `check` allowed it. A discard is always possible.
APPROVABLE = frozenset({Status.APPROVAL_POSSIBLE, Status.CONFIRMATION_NEEDED})


@dataclass
class Api:
    jobs: JobStore
    photos: PhotoBucket
    start_analysis: Callable[[str, str], None]  # (owner, job id): invokes the analysis Lambda


def response(status: int, body: object | None = None) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": "" if body is None else json.dumps(body, ensure_ascii=False),
    }


def _error(status: int, code: str, retryable: bool = False) -> dict[str, Any]:
    return response(status, {"code": code, "retryable": retryable})


def owner_of(event: dict[str, Any]) -> str | None:
    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims")
    sub = claims.get("sub") if isinstance(claims, dict) else None
    return sub if isinstance(sub, str) and _OWNER.fullmatch(sub) else None


def _body(event: dict[str, Any]) -> str | None:
    """The request body as text, or None if it is too large or not text."""
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        return None
    if len(body.encode("utf-8")) > REQUEST_MAX_BYTES:
        return None
    return body


def handle(api: Api, event: dict[str, Any]) -> dict[str, Any]:
    owner = owner_of(event)
    if owner is None:
        return _error(401, "unauthorized")
    route = event.get("routeKey", "")
    if route == "POST /api/upload-target":
        return response(200, api.photos.upload_target(owner).model_dump())
    if route == "POST /api/analysis":
        return _start(api, owner, event)
    if route == "GET /api/analysis/{id}":
        return _state(api, owner, (event.get("pathParameters") or {}).get("id"))
    if route == "POST /api/decision":
        return _decide(api, owner, event)
    return _error(404, "not_found")


def _start(api: Api, owner: str, event: dict[str, Any]) -> dict[str, Any]:
    body = _body(event)
    if body is None:
        return _error(413, "request_too_large")
    try:
        request = AnalysisRequest.model_validate_json(body)
    except ValidationError:
        return _error(400, "invalid_request")
    if request.upload_id is not None and not is_id(request.upload_id):
        return _error(400, "invalid_request")
    job = new_job(owner, new_id(), upload_id=request.upload_id, description=request.description)
    api.jobs.create(job)
    api.start_analysis(owner, job.id)
    return response(202, AnalysisStarted(id=job.id).model_dump())


def _state(api: Api, owner: str, job_id: object) -> dict[str, Any]:
    # A malformed id is not even looked up, and answers like an unknown one.
    job = api.jobs.get(owner, job_id) if is_id(job_id) else None
    if job is None:
        return _error(404, "not_found")
    return response(200, job.state().model_dump(mode="json"))


def _decide(api: Api, owner: str, event: dict[str, Any]) -> dict[str, Any]:
    body = _body(event)
    if body is None:
        return _error(413, "request_too_large")
    try:
        decision = Decision.model_validate_json(body)
    except ValidationError:
        return _error(400, "invalid_request")
    job = api.jobs.get(owner, decision.id) if is_id(decision.id) else None
    if job is None:
        return _error(404, "not_found")
    if job.status != AnalysisStatus.DONE:
        return _error(409, "not_done")
    # The stored result decides, never the app: a changed request cannot approve a referral.
    if decision.approved and (job.analysis is None or job.analysis.check.status not in APPROVABLE):
        return _error(409, "not_approvable")
    try:
        api.jobs.decide(owner, decision.id, decision.approved)
    except Conflict:
        again = api.jobs.get(owner, decision.id)
        if again is None or again.approved != decision.approved:
            return _error(409, "already_decided")
    return response(204)
