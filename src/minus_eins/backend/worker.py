"""The analysis Lambda: photo or description in, checked proposal out, stored with the job.

Invoked asynchronously by the API Lambda with `{"owner", "id"}`, never by the app. Runs at most
once per job: a job that is no longer pending is left alone, so a second delivery costs nothing.
Errors become a stored `ApiError`; what escapes (a timeout) is caught by the on-failure
destination (`failure.py`).
"""

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from botocore.exceptions import ClientError, ConnectTimeoutError, ReadTimeoutError

from minus_eins.agent.session import Outcome
from minus_eins.api import PAUSED, Analysis, ApiError
from minus_eins.aws_errors import BUSY_ERRORS
from minus_eins.backend import telemetry
from minus_eins.backend.jobs import Conflict, Job, JobStore
from minus_eins.backend.photos import PhotoBucket, PhotoMissing, is_id
from minus_eins.check import CheckResult, Status, check
from minus_eins.image import PhotoUnreadable, prepare_photo
from minus_eins.models import Recognition, Usage
from minus_eins.recognize import RecognitionFailed
from minus_eins.waste_guide import WasteEntry


class Recognizer(Protocol):
    def photo(self, jpeg: bytes) -> tuple[Recognition, Usage]: ...
    def description(self, text: str) -> tuple[Recognition, Usage]: ...


# What the agent returns: proposal, the hits search gave it, tokens, maybe one question.
Proposed = Outcome
Proposer = Callable[[Recognition], Proposed]
ASKED = "Rückfrage: {question} Bitte ein neues Foto oder eine kurze Beschreibung."


class GuideOutdated(Exception):
    pass


@dataclass
class Worker:
    jobs: JobStore
    photos: PhotoBucket
    recognizer: Recognizer
    propose: Proposer
    guide: Callable[[], Mapping[str, WasteEntry]]  # raises GuideOutdated
    prices: tuple[float, float] | None = None  # dollars per million tokens, in and out


def _failure(error: Exception) -> ApiError:
    """Which errors the app may offer to try again. Unknown ones are not retryable."""
    if isinstance(error, PhotoMissing):
        return ApiError(code="photo_missing", retryable=False)
    if isinstance(error, PhotoUnreadable):
        return ApiError(code="photo_unreadable", retryable=False)
    if isinstance(error, RecognitionFailed):
        return ApiError(code="recognition_failed", retryable=True)
    if isinstance(error, GuideOutdated):
        return ApiError(code="guide_outdated", retryable=False)
    if isinstance(error, ReadTimeoutError | ConnectTimeoutError):
        return ApiError(code="model_busy", retryable=True)
    if isinstance(error, ClientError):
        error_code = error.response.get("Error", {}).get("Code")
        if error_code == "AccessDeniedException":
            # The budget's Bedrock deny (cost brake): no use trying again before a release.
            return ApiError(code=PAUSED, retryable=False)
        busy = error_code in BUSY_ERRORS
        return ApiError(code="model_busy" if busy else "internal", retryable=busy)
    return ApiError(code="internal", retryable=False)


def run(worker: Worker, event: dict[str, Any]) -> None:
    owner, job_id = event.get("owner"), event.get("id")
    if not isinstance(owner, str) or not is_id(job_id):
        return
    job = worker.jobs.get(owner, job_id)
    if job is None or job.status != "pending":
        return  # unknown, or done already: a repeated delivery changes nothing

    started = time.monotonic()
    usage = Usage()
    try:
        analysis = _analyze(worker, job, usage)
    except Exception as error:  # noqa: BLE001 - every error must end the job, not hang it
        failure = _failure(error)
        _store(lambda: worker.jobs.fail(owner, job_id, failure))
        telemetry.analysis_finished(
            function=telemetry.ANALYSIS,
            outcome="failed",
            milliseconds=_ms(started),
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cost_usd=_cost(worker, usage),
            error_code=f"{failure.code}:{type(error).__name__}",
        )
        return
    _store(lambda: worker.jobs.finish(owner, job_id, analysis))
    telemetry.analysis_finished(
        function=telemetry.ANALYSIS,
        outcome=analysis.check.status.value,
        milliseconds=_ms(started),
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cost_usd=_cost(worker, usage),
        rule=analysis.check.rule,
    )


def _analyze(worker: Worker, job: Job, usage: Usage) -> Analysis:
    guide = worker.guide()  # first: without a current guide no proposal can be checked
    if job.upload_id is not None:
        # The browser removed metadata already; this is the second lock, not the only one.
        jpeg = prepare_photo(worker.photos.take(job.owner, job.upload_id))
        recognition, used = worker.recognizer.photo(jpeg)
    elif job.description is not None:
        recognition, used = worker.recognizer.description(job.description)
    else:
        raise ValueError("Auftrag ohne Foto und ohne Beschreibung")
    _add(usage, used)
    proposed = worker.propose(recognition)
    _add(usage, proposed.usage)
    if proposed.stopped == "question" and proposed.question:
        # Not approvable, and the app offers a new photo or a description right there.
        result = CheckResult(
            status=Status.NEW_PHOTO,
            reason=ASKED.format(question=proposed.question),
            rule="agent_question",
        )
    else:
        result = check(
            recognition,
            proposed.proposal,
            guide,
            retrieved=[hit.waste_type for hit in proposed.hits],
        )
    return Analysis(id=job.id, recognition=recognition, proposal=proposed.proposal, check=result)


def _store(write: Callable[[], None]) -> None:
    try:
        write()
    except Conflict:
        pass  # another delivery finished first; its result stands


def _add(total: Usage, part: Usage) -> None:
    total.input_tokens += part.input_tokens
    total.output_tokens += part.output_tokens
    total.milliseconds += part.milliseconds


def _cost(worker: Worker, usage: Usage) -> float | None:
    if worker.prices is None:
        return None
    price_in, price_out = worker.prices
    return (usage.input_tokens * price_in + usage.output_tokens * price_out) / 1_000_000


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)
