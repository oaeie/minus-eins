"""Lambda entry points. Here, and only here, the backend meets real AWS clients.

`build_*` take the environment and a client factory, so tests check the wiring with fakes.
The handlers build once per Lambda instance and reuse the clients across invocations.
"""

import json
import os
from collections.abc import Callable, Mapping
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

from botocore.config import Config

from minus_eins import recognize, rules, waste_guide
from minus_eins.agent.guardrail import screen
from minus_eins.agent.session import CsvCollectionPoints
from minus_eins.agent.strands_agent import make_proposer
from minus_eins.backend import brake, failure, http_api, worker
from minus_eins.backend.jobs import DynamoJobStore
from minus_eins.backend.limits import (
    BEDROCK_CONNECT_TIMEOUT_S,
    BEDROCK_MAX_ATTEMPTS,
    BEDROCK_READ_TIMEOUT_S,
)
from minus_eins.backend.photos import PhotoBucket
from minus_eins.models import Recognition, Usage

ClientFactory = Callable[..., Any]

BEDROCK_CONFIG = Config(
    connect_timeout=BEDROCK_CONNECT_TIMEOUT_S,
    read_timeout=BEDROCK_READ_TIMEOUT_S,
    retries={"mode": "standard", "max_attempts": BEDROCK_MAX_ATTEMPTS},
)
# Presigned POST to the regional host (bucket.s3.<region>.amazonaws.com), the one CSP and CORS
# of infra/parts/storage.py name. botocore's default is the global host, which the browser
# would block, and which answers outside us-east-1 with a redirect.
S3_CONFIG = Config(s3={"addressing_style": "virtual"})


class Settings:
    """Everything from the environment, checked before the first request is served."""

    def __init__(self, env: Mapping[str, str]) -> None:
        self.env = env

    def need(self, name: str) -> str:
        value = self.env.get(name, "").strip()
        if not value:
            raise RuntimeError(f"Umgebungsvariable fehlt: {name}")
        return value

    @property
    def model_id(self) -> str:
        model_id = self.need("MODEL_ID")
        # Data stays in the EU: only EU inference profiles, never `global.` or `us.`.
        if not model_id.startswith("eu."):
            raise RuntimeError(f"Nur EU-Inferenzprofile erlaubt, nicht {model_id}")
        return model_id

    @property
    def region(self) -> str:
        region = self.need("AWS_REGION")
        if not region.startswith("eu-"):
            raise RuntimeError(f"Nur EU-Regionen erlaubt, nicht {region}")
        return region

    @property
    def prices(self) -> tuple[float, float] | None:
        price_in, price_out = self.env.get("PRICE_INPUT"), self.env.get("PRICE_OUTPUT")
        return (float(price_in), float(price_out)) if price_in and price_out else None


def build_api(env: Mapping[str, str], client: ClientFactory) -> http_api.Api:
    settings = Settings(env)
    lambda_client = client("lambda", region_name=settings.region)
    function = settings.need("ANALYSIS_FUNCTION")

    def start(owner: str, job_id: str) -> None:
        lambda_client.invoke(
            FunctionName=function,
            InvocationType="Event",
            Payload=json.dumps({"owner": owner, "id": job_id}).encode(),
        )

    return http_api.Api(
        jobs=DynamoJobStore(
            client("dynamodb", region_name=settings.region), settings.need("TABLE_NAME")
        ),
        photos=PhotoBucket(
            client("s3", region_name=settings.region, config=S3_CONFIG),
            settings.need("PHOTO_BUCKET"),
        ),
        start_analysis=start,
    )


class BedrockRecognizer:
    def __init__(self, client: Any, model_id: str) -> None:
        self.client, self.model_id = client, model_id

    def photo(self, jpeg: bytes) -> tuple[Recognition, Usage]:
        return recognize.recognize(self.client, self.model_id, jpeg)

    def description(self, text: str) -> tuple[Recognition, Usage]:
        return recognize.recognize_description(self.client, self.model_id, text)


def _guide(path: Path) -> Callable[[], Any]:
    def load() -> Any:
        try:
            return waste_guide.load_guide(path, date.today())
        except ValueError as error:
            raise worker.GuideOutdated(str(error)) from error

    return load


def build_worker(
    env: Mapping[str, str], client: ClientFactory, model_factory: Callable[..., Any]
) -> worker.Worker:
    settings = Settings(env)
    region = settings.region
    runtime = client("bedrock-runtime", region_name=region, config=BEDROCK_CONFIG)
    agent_runtime = client("bedrock-agent-runtime", region_name=region, config=BEDROCK_CONFIG)
    knowledge_base = settings.need("KNOWLEDGE_BASE_ID")
    min_score = float(env.get("MIN_SCORE", "0") or 0)

    def search(text: str) -> list[rules.RuleHit]:
        return rules.find_rules(agent_runtime, knowledge_base, text, min_score=min_score)

    guardrail_id = env.get("GUARDRAIL_ID", "").strip()
    guard = (
        screen(runtime, guardrail_id, settings.need("GUARDRAIL_VERSION")) if guardrail_id else None
    )
    model = model_factory(
        model_id=settings.model_id,
        region_name=region,
        temperature=0,
        boto_client_config=BEDROCK_CONFIG,
    )
    return worker.Worker(
        jobs=DynamoJobStore(client("dynamodb", region_name=region), settings.need("TABLE_NAME")),
        photos=PhotoBucket(
            client("s3", region_name=region, config=S3_CONFIG), settings.need("PHOTO_BUCKET")
        ),
        recognizer=BedrockRecognizer(runtime, settings.model_id),
        propose=make_proposer(
            model, search, CsvCollectionPoints(Path(settings.need("POINTS_PATH"))), guard
        ),
        guide=_guide(Path(settings.need("GUIDE_PATH"))),
        prices=settings.prices,
    )


# --- Handlers: what Lambda calls ---------------------------------------------------------------


def _boto3_client(*args: Any, **kwargs: Any) -> Any:
    import boto3

    return boto3.client(*args, **kwargs)


@cache
def _api() -> http_api.Api:
    return build_api(os.environ, _boto3_client)


@cache
def _worker() -> worker.Worker:
    from strands.models import BedrockModel

    return build_worker(os.environ, _boto3_client, BedrockModel)


@cache
def _jobs() -> DynamoJobStore:
    settings = Settings(os.environ)
    dynamodb = _boto3_client("dynamodb", region_name=settings.region)
    return DynamoJobStore(dynamodb, settings.need("TABLE_NAME"))


def api_handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    return http_api.handle(_api(), event)


def analysis_handler(event: dict[str, Any], context: object) -> None:
    worker.run(_worker(), event)


def failure_handler(event: dict[str, Any], context: object) -> None:
    failure.handle(_jobs(), event)


def brake_handler(event: dict[str, Any], context: object) -> None:
    settings = Settings(os.environ)
    client = _boto3_client("lambda", region_name=settings.region)
    brake.apply(client, settings.need("ANALYSIS_FUNCTION"))
