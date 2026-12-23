"""Contract between backend and app. The app generates its types from this schema.

Flow (stage 4): get an upload target, upload the photo straight to S3, request the analysis,
then the user approves or discards. Without approval nothing happens.
"""

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from pydantic.json_schema import models_json_schema

from minus_eins.check import CheckResult
from minus_eins.models import Proposal, Recognition


class UploadTarget(BaseModel):
    """Presigned URL for the direct upload to S3. The photo never passes through the Lambda."""

    url: str
    key: str


class AnalysisRequest(BaseModel):
    key: str


class Analysis(BaseModel):
    id: str
    recognition: Recognition
    proposal: Proposal
    check: CheckResult


class Decision(BaseModel):
    id: str
    approved: bool


MODELS: list[type[BaseModel]] = [UploadTarget, AnalysisRequest, Analysis, Decision]


def schema() -> dict[str, Any]:
    _, combined = models_json_schema([(m, "validation") for m in MODELS], title="Minus Eins API")
    return combined


def write_schema(target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(schema(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
