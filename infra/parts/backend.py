"""The Lambdas of the app: API, analysis and the on-failure handler of the analysis."""

import aws_cdk as cdk
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_lambda_destinations as destinations
from constructs import Construct

from minus_eins.backend import brake, limits
from minus_eins.backend.photos import UPLOAD_PREFIX
from parts.common import Function, allow, function_arn
from parts.knowledge import Guardrail, KnowledgeBase
from parts.storage import Storage


class Backend(Construct):
    def __init__(
        self,
        scope: Construct,
        id: str,
        *,
        code: lambda_.Code,
        model_id: str,
        prices: tuple[float, float],
        min_score: float,
        reserved_concurrency: int | None,
        storage: Storage,
        knowledge: KnowledgeBase,
        guardrail: Guardrail,
    ) -> None:
        super().__init__(scope, id)
        region, account = cdk.Aws.REGION, cdk.Aws.ACCOUNT_ID
        table = storage.table.table_arn
        uploads = storage.photos.arn_for_objects(f"{UPLOAD_PREFIX}/*")
        storage_env = {
            "TABLE_NAME": storage.table.table_name,
            "PHOTO_BUCKET": storage.photos.bucket_name,
        }

        self.api = Function(
            self,
            "api",
            code=code,
            handler="api_handler",
            timeout_s=limits.API_LAMBDA_TIMEOUT_S,
            memory_mb=256,
            environment={**storage_env, "ANALYSIS_FUNCTION": brake.ANALYSIS_FUNCTION},
            rights=[
                allow(["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], [table]),
                # The presigned POST is signed with this role: it may only write photos.
                allow(["s3:PutObject"], [uploads]),
                allow(["lambda:InvokeFunction"], [function_arn(brake.ANALYSIS_FUNCTION)]),
            ],
        )

        profile = f"arn:aws:bedrock:{region}:{account}:inference-profile/{model_id}"
        base_model = model_id.removeprefix("eu.")
        model_calls = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
        analysis_env = {
            **storage_env,
            "MODEL_ID": model_id,
            "KNOWLEDGE_BASE_ID": knowledge.knowledge_base.attr_knowledge_base_id,
            "GUARDRAIL_ID": guardrail.guardrail.attr_guardrail_id,
            "GUARDRAIL_VERSION": guardrail.version.attr_version,
            # build-lambda.sh copies data/ into the package; Lambda unpacks it to /var/task.
            "GUIDE_PATH": "/var/task/data/waste-guide.csv",
            "POINTS_PATH": "/var/task/data/collection-points.csv",
            "MIN_SCORE": str(min_score),
        }
        analysis_env["PRICE_INPUT"], analysis_env["PRICE_OUTPUT"] = map(str, prices)
        self.analysis = Function(
            self,
            "analysis",
            code=code,
            handler="analysis_handler",
            timeout_s=limits.ANALYSIS_LAMBDA_TIMEOUT_S,
            memory_mb=1024,
            environment=analysis_env,
            reserved=reserved_concurrency,
            rights=[
                allow(["dynamodb:GetItem", "dynamodb:UpdateItem"], [table]),
                allow(["s3:GetObject", "s3:DeleteObject"], [uploads]),
                # Converse for recognition, ConverseStream for the agent: the EU profile only,
                # and the base model only when called through that profile.
                allow(model_calls, [profile]),
                allow(
                    model_calls,
                    [f"arn:aws:bedrock:eu-*::foundation-model/{base_model}"],
                    StringLike={"bedrock:InferenceProfileArn": profile},
                ),
                allow(["bedrock:Retrieve"], [knowledge.knowledge_base.attr_knowledge_base_arn]),
                allow(["bedrock:ApplyGuardrail"], [guardrail.guardrail.attr_guardrail_arn]),
            ],
        )
        failure = Function(
            self,
            "analysis-failure",
            code=code,
            handler="failure_handler",
            timeout_s=10,
            memory_mb=256,
            environment={"TABLE_NAME": storage.table.table_name},
            rights=[allow(["dynamodb:GetItem", "dynamodb:UpdateItem"], [table])],
        )
        # No retry: a second run would cost a second model call. Failures end the job instead.
        # CDK grants the analysis role the right to invoke the failure function.
        self.analysis.function.configure_async_invoke(
            retry_attempts=0,
            max_event_age=cdk.Duration.seconds(limits.APP_WAIT_S * 2),
            on_failure=destinations.LambdaDestination(
                failure.function  # pyright: ignore[reportArgumentType]
            ),
        )
