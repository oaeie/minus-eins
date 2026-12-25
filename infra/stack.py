"""All AWS resources of Minus Eins (stages 2 to 4) as one CDK stack.

`infra/app.py` reads the settings from `.env` and builds this stack; `cdk synth` turns it into a
CloudFormation template, `cdk deploy` hands it to CloudFormation (state and rollback stay in AWS).
The parts live in infra/parts/, one construct per concern; this file only wires them together.
Account number and e-mail address come from the environment, never from the repo. Unit tests
synthesize the template offline (tests/infra/).

Idle cost, as of 2026-12 (prices via aws-knowledge): practically 0 $. Lambda, API Gateway,
DynamoDB on demand, CloudFront, SNS and Cognito Lite (10,000 MAU free) cost only when used.
Two conditions: the 4 alarms are free within the 10 free alarm metrics of the account, and the
budget with actions is free as one of the first two such budgets of the account (otherwise
about 3 $ a month). Stored data (a few hundred small S3 objects, ~200 vectors, logs for 14 days,
the Lambda packages in the CDK bootstrap bucket) is far below one cent a month. Costs arise per
analysis: Bedrock tokens, Retrieve, Guardrail text units, and once per sync: embeddings.
"""

from dataclasses import dataclass, field
from typing import Any

import aws_cdk as cdk
from aws_cdk import aws_lambda as lambda_
from constructs import Construct
from parts.api import Api
from parts.backend import Backend
from parts.cost_brake import CostBrake
from parts.delivery import Delivery
from parts.knowledge import Guardrail, KnowledgeBase
from parts.storage import Storage

STACK_NAME = "minus-eins"
MAX_ACTIONS_PER_BUDGET = 10  # AWS Budgets quota


@dataclass(frozen=True)
class Settings:
    """What app.py reads from `.env`. Checked on creation, so a stack never sees bad values."""

    region: str
    model_id: str  # an EU inference profile, e.g. eu.amazon.nova-2-lite-v1:0
    lambda_package: str  # folder built by infra/build-lambda.sh
    prices: tuple[float, float]  # dollars per million tokens, in and out: for the cost alarms
    # Required by app.py (ALERT_EMAIL in .env); optional only for tests.
    alert_email: str | None = None
    monthly_budget_usd: float = 10.0
    # Percent of the budget at which Bedrock is denied. A reversed step stays off for the rest
    # of the month, so the next step limits what a release lets through.
    brake_steps: tuple[int, ...] = (100, 200, 300)
    # Share of the monthly budget the analysis may cost in one hour, or in one day.
    hourly_cost_share: float = 0.05
    daily_cost_share: float = 0.2
    hourly_analysis_alarm: int = 200
    # Reserved concurrency needs 100 unreserved units left in the account; new accounts often
    # have a limit of 10. None: no reservation, the brake still sets 0 when it fires.
    reserved_concurrency: int | None = None
    api_burst: int = 5
    api_rate: float = 2.0
    min_score: float = 0.0
    tags: dict[str, str] = field(default_factory=lambda: {"project": "minus-eins"})

    def __post_init__(self) -> None:
        if not self.region.startswith("eu-"):
            raise ValueError(f"Nur EU-Regionen, nicht {self.region}")
        if not self.model_id.startswith("eu."):
            raise ValueError(f"Nur EU-Inferenzprofile, nicht {self.model_id}")
        steps = self.brake_steps
        if not steps or list(steps) != sorted(set(steps)) or steps[0] <= 0:
            raise ValueError(f"Bremsstufen aufsteigend, ohne Doppelte, über 0: {steps}")
        if len(steps) > MAX_ACTIONS_PER_BUDGET:
            raise ValueError(f"Höchstens {MAX_ACTIONS_PER_BUDGET} Bremsstufen (AWS-Grenze)")
        if min(self.prices) <= 0:
            raise ValueError(f"Preise pro Million Tokens über 0: {self.prices}")


class MinusEinsStack(cdk.Stack):
    def __init__(self, scope: Construct, id: str, *, settings: Settings, **kwargs: Any) -> None:
        super().__init__(scope, id, **kwargs)
        for key, value in settings.tags.items():
            cdk.Tags.of(self).add(key, value)
        # One package for all functions; CDK uploads it to the bootstrap bucket by its hash.
        code = lambda_.Code.from_asset(settings.lambda_package)

        storage = Storage(self, "storage")
        knowledge = KnowledgeBase(self, "knowledge", documents=storage.documents)
        guardrail = Guardrail(self, "guardrail")
        backend = Backend(
            self,
            "backend",
            code=code,
            model_id=settings.model_id,
            prices=settings.prices,
            min_score=settings.min_score,
            reserved_concurrency=settings.reserved_concurrency,
            storage=storage,
            knowledge=knowledge,
            guardrail=guardrail,
        )
        api = Api(
            self,
            "api",
            handler=backend.api.function,
            burst=settings.api_burst,
            rate=settings.api_rate,
        )
        delivery = Delivery(self, "delivery", storage=storage, http_api=api.http_api)
        CostBrake(
            self,
            "cost-brake",
            code=code,
            analysis=backend.analysis,
            monthly_budget_usd=settings.monthly_budget_usd,
            steps=settings.brake_steps,
            hourly_share=settings.hourly_cost_share,
            daily_share=settings.daily_cost_share,
            hourly_analyses=settings.hourly_analysis_alarm,
            alert_email=settings.alert_email,
        )

        # What the deploy steps (docs/etappen/4-app.md) and .env need afterwards.
        outputs = {
            "AppUrl": delivery.url,
            "ApiEndpoint": api.http_api.api_endpoint,
            "UserPoolId": api.users.user_pool_id,
            "AppClientId": api.client.user_pool_client_id,
            "KnowledgeBaseId": knowledge.knowledge_base.attr_knowledge_base_id,
            "DataSourceId": knowledge.data_source.attr_data_source_id,
            "DocumentsBucket": storage.documents.bucket_name,
            "AppBucket": storage.app.bucket_name,
            "PhotosBucket": storage.photos.bucket_name,
            "Table": storage.table.table_name,
            "GuardrailId": guardrail.guardrail.attr_guardrail_id,
            "GuardrailVersion": guardrail.version.attr_version,
        }
        for name, value in outputs.items():
            cdk.CfnOutput(self, name, value=value)
