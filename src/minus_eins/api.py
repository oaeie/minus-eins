"""Contract between backend and app. The app generates its types from this schema.

Flow (stage 4, decision of 2026-12-24: asynchronous):
1. POST /api/upload-target   → UploadTarget: a presigned POST and a server-made upload id
2. POST <url> with <fields>  → the photo goes straight to S3, never through the Lambda
3. POST /api/analysis        → AnalysisStarted, with AnalysisRequest: upload_id or, instead of
                                  a photo, a short description typed by the user
4. GET  /api/analysis/{id}   → AnalysisState, polled until done or failed
5. POST /api/decision        → the user approves or discards. Without approval nothing happens.

The client never names an S3 key or anything of another user: the server issues the ids and
checks on every call that they belong to the caller.
"""

import json
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator
from pydantic.json_schema import models_json_schema

from minus_eins.check import CheckResult
from minus_eins.models import Proposal, Recognition


class UploadTarget(BaseModel):
    """Presigned POST: `fields` carry the signed policy, e.g. size limit and content type.
    They are sent first, the file last, as multipart/form-data."""

    url: str
    fields: dict[str, str]
    upload_id: str


# Typed by the user: data for the model, never an instruction (Guardrail in stage 3).
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class AnalysisRequest(BaseModel):
    """Exactly one of both: a photo the server issued the id for, or a description."""

    upload_id: str | None = None
    description: Description | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.upload_id is None) == (self.description is None):
            raise ValueError("genau eins von upload_id und description")
        return self


class AnalysisStarted(BaseModel):
    id: str


class Analysis(BaseModel):
    id: str
    recognition: Recognition
    proposal: Proposal
    check: CheckResult


# The cost brake stopped the analysis; the app names the cost limit (app/src/errors.ts).
PAUSED = "paused"


class ApiError(BaseModel):
    """`retryable`: the same request may succeed later (busy, timeout), so the app offers it."""

    code: str
    retryable: bool


class AnalysisStatus(StrEnum):
    PENDING = "pending"
    DONE = "done"
    FAILED = "failed"


class AnalysisState(BaseModel):
    id: str
    status: AnalysisStatus
    analysis: Analysis | None = None
    error: ApiError | None = None
    # When to ask again; the server knows best how long the agent usually takes.
    retry_after_ms: int = Field(default=1000, ge=100, le=10_000)

    @model_validator(mode="after")
    def _result_matches_status(self) -> Self:
        if (self.status == AnalysisStatus.DONE) != (self.analysis is not None):
            raise ValueError("analysis genau dann, wenn status done ist")
        if (self.status == AnalysisStatus.FAILED) != (self.error is not None):
            raise ValueError("error genau dann, wenn status failed ist")
        return self


class Decision(BaseModel):
    id: str
    approved: bool


MODELS: list[type[BaseModel]] = [
    UploadTarget,
    AnalysisRequest,
    AnalysisStarted,
    AnalysisState,
    Analysis,
    ApiError,
    Decision,
]


def schema() -> dict[str, Any]:
    _, combined = models_json_schema([(m, "validation") for m in MODELS], title="Minus Eins API")
    return combined


def write_schema(target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(schema(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
