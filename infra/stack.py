# pyright: reportArgumentType=false
# jsii describes CDK interfaces (IFunction, IPrincipal …) as Protocols whose parameter names differ
# from the classes (`_scope` vs `scope`), so pyright rejects valid calls. Tests check them.
"""All AWS resources of Minus Eins (stages 2 to 4) as one CDK stack.

`infra/app.py` reads the settings from `.env` and builds this stack; `cdk synth` turns it into a
CloudFormation template, `cdk deploy` hands it to CloudFormation (state and rollback stay in AWS).
Account number and e-mail address come from the environment, never from this file. Unit tests
synthesize the template offline and check it with `aws_cdk.assertions`.

Idle cost, as of 2026-12 (prices via aws-knowledge): practically 0 $. Lambda, API Gateway,
DynamoDB on demand, CloudFront, SNS, Budgets (two action budgets free, any number of actions)
and Cognito Lite (10,000 MAU free) cost only when used. Stored data (a few hundred small S3
objects, ~200 vectors, logs for 14 days, the Lambda package in the CDK bootstrap bucket) is far
below one cent a month. Costs arise per analysis: Bedrock tokens, Retrieve, Guardrail text
units, and once per sync: embeddings of ~200 short entries.
"""

from dataclasses import dataclass, field
from typing import Any

import aws_cdk as cdk
from aws_cdk import aws_apigatewayv2 as apigw
from aws_cdk import aws_apigatewayv2_authorizers as authorizers
from aws_cdk import aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_bedrock as bedrock
from aws_cdk import aws_budgets as budgets
from aws_cdk import aws_cloudfront as cloudfront
from aws_cdk import aws_cloudfront_origins as origins
from aws_cdk import aws_cloudwatch as cloudwatch
from aws_cdk import aws_cloudwatch_actions as cloudwatch_actions
from aws_cdk import aws_cognito as cognito
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_lambda_destinations as destinations
from aws_cdk import aws_logs as logs
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3vectors as s3vectors
from aws_cdk import aws_sns as sns
from aws_cdk import aws_sns_subscriptions as subscriptions
from constructs import Construct

from minus_eins.backend import brake, limits, telemetry
from minus_eins.backend.photos import UPLOAD_PREFIX

STACK_NAME = "minus-eins"
EMBEDDING_MODEL = "amazon.titan-embed-text-v2:0"
EMBEDDING_DIMENSIONS = 1024
RUNTIME = lambda_.Runtime.PYTHON_3_14
ARCHITECTURE = lambda_.Architecture.ARM_64  # Graviton: cheaper per millisecond than x86
LOG_RETENTION = logs.RetentionDays.TWO_WEEKS
MAX_ACTIONS_PER_BUDGET = 10  # AWS Budgets quota


@dataclass
class Settings:
    region: str
    model_id: str  # an EU inference profile, e.g. eu.amazon.nova-2-lite-v1:0
    lambda_package: str  # folder built by infra/build-lambda.sh
    # Required by app.py (ALERT_EMAIL in .env); optional only for tests.
    alert_email: str | None = None
    monthly_budget_usd: float = 10.0
    # Percent of the budget at which Bedrock is denied. A reversed step stays off for the rest
    # of the month, so the next step limits what a release lets through.
    brake_steps: tuple[int, ...] = (100, 200, 300)
    # Reserved concurrency needs 100 unreserved units left in the account; new accounts often
    # have a limit of 10. None: no reservation, the brake still sets 0 when it fires.
    reserved_concurrency: int | None = None
    hourly_token_alarm: int = 2_000_000
    hourly_analysis_alarm: int = 200
    api_burst: int = 5
    api_rate: float = 2.0
    prices: tuple[float, float] | None = None
    min_score: float = 0.0
    tags: dict[str, str] = field(default_factory=lambda: {"project": "minus-eins"})

    def check(self) -> None:
        if not self.region.startswith("eu-"):
            raise ValueError(f"Nur EU-Regionen, nicht {self.region}")
        if not self.model_id.startswith("eu."):
            raise ValueError(f"Nur EU-Inferenzprofile, nicht {self.model_id}")
        steps = self.brake_steps
        if not steps or list(steps) != sorted(set(steps)) or steps[0] <= 0:
            raise ValueError(f"Bremsstufen aufsteigend, ohne Doppelte, über 0: {steps}")
        if len(steps) > MAX_ACTIONS_PER_BUDGET:
            raise ValueError(f"Höchstens {MAX_ACTIONS_PER_BUDGET} Bremsstufen (AWS-Grenze)")


# --- Helpers -----------------------------------------------------------------------------------


def allow(actions: list[str], resources: list[str], **condition: Any) -> iam.PolicyStatement:
    return iam.PolicyStatement(actions=actions, resources=resources, conditions=condition or None)


def private_bucket(
    scope: Construct, name: str, *, bucket_name: str | None = None, expire_days: int | None = None
) -> s3.Bucket:
    """No public access, SSE-S3, TLS only, no versioning (deleted photos must be gone)."""
    lifecycle = (
        [
            s3.LifecycleRule(
                id="photos-expire",
                prefix=f"{UPLOAD_PREFIX}/",
                expiration=cdk.Duration.days(expire_days),
                abort_incomplete_multipart_upload_after=cdk.Duration.days(1),
            )
        ]
        if expire_days is not None
        else None
    )
    return s3.Bucket(
        scope,
        name,
        bucket_name=bucket_name,
        block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
        encryption=s3.BucketEncryption.S3_MANAGED,
        enforce_ssl=True,
        object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
        versioned=False,
        lifecycle_rules=lifecycle,
        # Empty buckets go with the stack; full ones stay and must be emptied by hand.
        removal_policy=cdk.RemovalPolicy.DESTROY,
    )


def lambda_role(scope: Construct, name: str) -> iam.Role:
    """Trusts only Lambda, exactly as the Lambda docs show it. No managed policy: CDK's default
    (AWSLambdaBasicExecutionRole) would allow logs on every log group."""
    return iam.Role(scope, f"{name}-role", assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"))


def service_role(scope: Construct, name: str, service: str, source_arn: str) -> iam.Role:
    """Only this service, only for this account and these resources (confused deputy)."""
    return iam.Role(
        scope,
        name,
        assumed_by=iam.ServicePrincipal(
            service,
            conditions={
                "StringEquals": {"aws:SourceAccount": cdk.Aws.ACCOUNT_ID},
                "ArnLike": {"aws:SourceArn": source_arn},
            },
        ),
    )


# --- The stack ---------------------------------------------------------------------------------


class MinusEinsStack(cdk.Stack):
    def __init__(self, scope: Construct, settings: Settings, **kwargs: Any) -> None:
        settings.check()
        super().__init__(scope, STACK_NAME, **kwargs)
        for key, value in settings.tags.items():
            cdk.Tags.of(self).add(key, value)
        region, account = cdk.Aws.REGION, cdk.Aws.ACCOUNT_ID
        code = lambda_.Code.from_asset(settings.lambda_package)

        # --- Storage ---------------------------------------------------------------------------
        # A fixed name, so the upload host for CSP and CORS is known before the bucket exists
        # (otherwise bucket → CORS → CloudFront → headers → bucket would be a cycle).
        photos_name = f"minus-eins-photos-{account}-{region}"
        photos_host = f"https://{photos_name}.s3.{region}.amazonaws.com"
        photos = private_bucket(
            self, "photos", bucket_name=photos_name, expire_days=limits.PHOTO_EXPIRATION_DAYS
        )
        documents = private_bucket(self, "documents")
        app = private_bucket(self, "app")

        table = dynamodb.Table(
            self,
            "analyses",
            partition_key=dynamodb.Attribute(name="owner", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute="expires_at",
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )

        # --- Knowledge base (stage 2) ----------------------------------------------------------
        vectors = s3vectors.CfnVectorBucket(self, "vectors")
        index = s3vectors.CfnIndex(
            self,
            "rules-index",
            vector_bucket_arn=vectors.attr_vector_bucket_arn,
            data_type="float32",
            dimension=EMBEDDING_DIMENSIONS,
            distance_metric="cosine",
            # Cannot be changed later: the chunk text is not filterable, so it does not count
            # against the small filterable metadata limit.
            metadata_configuration=s3vectors.CfnIndex.MetadataConfigurationProperty(
                non_filterable_metadata_keys=["AMAZON_BEDROCK_TEXT"]
            ),
        )
        embedding_arn = f"arn:aws:bedrock:{region}::foundation-model/{EMBEDDING_MODEL}"
        kb_role = service_role(
            self,
            "knowledge-base-role",
            "bedrock.amazonaws.com",
            f"arn:aws:bedrock:{region}:{account}:knowledge-base/*",
        )
        kb_role.attach_inline_policy(
            iam.Policy(
                self,
                "knowledge-base-access",
                statements=[
                    allow(["bedrock:InvokeModel"], [embedding_arn]),
                    # Only our own bucket, even if a bucket of that name changes hands.
                    allow(
                        ["s3:ListBucket"],
                        [documents.bucket_arn],
                        StringEquals={"aws:ResourceAccount": account},
                    ),
                    allow(
                        ["s3:GetObject"],
                        [documents.arn_for_objects("*")],
                        StringEquals={"aws:ResourceAccount": account},
                    ),
                    allow(
                        [
                            "s3vectors:PutVectors",
                            "s3vectors:GetVectors",
                            "s3vectors:DeleteVectors",
                            "s3vectors:QueryVectors",
                            "s3vectors:GetIndex",
                        ],
                        [index.attr_index_arn],
                    ),
                ],
            )
        )
        kb = bedrock.CfnKnowledgeBase
        knowledge_base = kb(
            self,
            "rules",
            name="minus-eins-rules",
            role_arn=kb_role.role_arn,
            knowledge_base_configuration=kb.KnowledgeBaseConfigurationProperty(
                type="VECTOR",
                vector_knowledge_base_configuration=kb.VectorKnowledgeBaseConfigurationProperty(
                    embedding_model_arn=embedding_arn,
                    embedding_model_configuration=kb.EmbeddingModelConfigurationProperty(
                        bedrock_embedding_model_configuration=kb.BedrockEmbeddingModelConfigurationProperty(
                            dimensions=EMBEDDING_DIMENSIONS, embedding_data_type="FLOAT32"
                        )
                    ),
                ),
            ),
            storage_configuration=kb.StorageConfigurationProperty(
                type="S3_VECTORS",
                s3_vectors_configuration=kb.S3VectorsConfigurationProperty(
                    index_arn=index.attr_index_arn
                ),
            ),
        )
        # The role needs its rights before Bedrock checks them on creation.
        knowledge_base.node.add_dependency(kb_role)
        ds = bedrock.CfnDataSource
        data_source = ds(
            self,
            "waste-guide",
            name="waste-guide",
            knowledge_base_id=knowledge_base.attr_knowledge_base_id,
            data_source_configuration=ds.DataSourceConfigurationProperty(
                type="S3",
                s3_configuration=ds.S3DataSourceConfigurationProperty(
                    bucket_arn=documents.bucket_arn
                ),
            ),
            # One document per entry already: splitting would only separate type from route.
            vector_ingestion_configuration=ds.VectorIngestionConfigurationProperty(
                chunking_configuration=ds.ChunkingConfigurationProperty(chunking_strategy="NONE")
            ),
        )

        # --- Guardrail (stage 3): on search hits; a fixed version, never DRAFT ----------------
        gr = bedrock.CfnGuardrail
        filters = [
            # A prompt attack only exists in input; the output strength must be NONE.
            gr.ContentFilterConfigProperty(
                type="PROMPT_ATTACK", input_strength="HIGH", output_strength="NONE"
            ),
            *[
                gr.ContentFilterConfigProperty(
                    type=kind, input_strength="MEDIUM", output_strength="MEDIUM"
                )
                for kind in ("HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT")
            ],
        ]
        guardrail = gr(
            self,
            "guardrail",
            name="minus-eins",
            blocked_input_messaging="Diese Eingabe kann ich nicht verarbeiten.",
            blocked_outputs_messaging="Dazu kann ich nichts vorschlagen.",
            content_policy_config=gr.ContentPolicyConfigProperty(filters_config=filters),
        )
        guardrail_version = bedrock.CfnGuardrailVersion(
            self,
            "guardrail-version",
            guardrail_identifier=guardrail.attr_guardrail_id,
            description="v1",
        )

        # --- Identity: one user, no sign-up ----------------------------------------------------
        users = cognito.UserPool(
            self,
            "users",
            feature_plan=cognito.FeaturePlan.LITE,
            self_sign_up_enabled=False,
            password_policy=cognito.PasswordPolicy(
                min_length=14,
                require_lowercase=True,
                require_uppercase=True,
                require_digits=True,
                require_symbols=False,
                temp_password_validity=cdk.Duration.days(1),
            ),
            deletion_protection=False,  # the whole stack must be removable
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )
        app_client = users.add_client(
            "app-client",
            generate_secret=False,  # a browser cannot keep a secret
            auth_flows=cognito.AuthFlow(user_srp=True),
            prevent_user_existence_errors=True,
            access_token_validity=cdk.Duration.hours(1),
            id_token_validity=cdk.Duration.hours(1),
            refresh_token_validity=cdk.Duration.days(7),
        )

        # --- Lambdas ---------------------------------------------------------------------------
        names = {
            kind: f"minus-eins-{kind}" for kind in ("api", "analysis", "analysis-failure", "brake")
        }
        assert names["analysis"] == brake.ANALYSIS_FUNCTION
        roles = {kind: lambda_role(self, kind) for kind in names}
        groups = {
            kind: logs.LogGroup(
                self,
                f"{kind}-logs",
                log_group_name=f"/aws/lambda/{name}",
                retention=LOG_RETENTION,
                removal_policy=cdk.RemovalPolicy.DESTROY,
            )
            for kind, name in names.items()
        }
        function_arn = {
            kind: f"arn:aws:lambda:{region}:{account}:function:{name}"
            for kind, name in names.items()
        }
        profile_arn = f"arn:aws:bedrock:{region}:{account}:inference-profile/{settings.model_id}"
        base_model = settings.model_id.removeprefix("eu.")
        uploads = photos.arn_for_objects(f"{UPLOAD_PREFIX}/*")

        def access(kind: str, *statements: iam.PolicyStatement) -> None:
            own_logs = allow(
                ["logs:CreateLogStream", "logs:PutLogEvents"], [groups[kind].log_group_arn]
            )
            roles[kind].attach_inline_policy(
                iam.Policy(self, f"{kind}-access", statements=[own_logs, *statements])
            )

        access(
            "api",
            allow(
                ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], [table.table_arn]
            ),
            # The presigned POST is signed with this role: it may only write photos.
            allow(["s3:PutObject"], [uploads]),
            allow(["lambda:InvokeFunction"], [function_arn["analysis"]]),
        )
        access(
            "analysis",
            allow(["dynamodb:GetItem", "dynamodb:UpdateItem"], [table.table_arn]),
            allow(["s3:GetObject", "s3:DeleteObject"], [uploads]),
            # Converse for recognition, ConverseStream for the agent: the EU profile only.
            allow(["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"], [profile_arn]),
            allow(
                ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                [f"arn:aws:bedrock:eu-*::foundation-model/{base_model}"],
                StringLike={"bedrock:InferenceProfileArn": profile_arn},
            ),
            allow(["bedrock:Retrieve"], [knowledge_base.attr_knowledge_base_arn]),
            allow(["bedrock:ApplyGuardrail"], [guardrail.attr_guardrail_arn]),
        )
        access(
            "analysis-failure",
            allow(["dynamodb:GetItem", "dynamodb:UpdateItem"], [table.table_arn]),
        )
        access("brake", allow(["lambda:PutFunctionConcurrency"], [function_arn["analysis"]]))

        base_env = {
            "TABLE_NAME": table.table_name,
            "PHOTO_BUCKET": photos.bucket_name,
            "ANALYSIS_FUNCTION": names["analysis"],
        }

        def function(
            kind: str,
            handler: str,
            timeout: int,
            memory: int,
            env: dict[str, str],
            reserved: int | None = None,
        ) -> lambda_.Function:
            fn = lambda_.Function(
                self,
                f"{kind}-function",
                function_name=names[kind],
                runtime=RUNTIME,
                architecture=ARCHITECTURE,
                handler=f"minus_eins.backend.entry.{handler}",
                code=code,
                role=roles[kind],
                timeout=cdk.Duration.seconds(timeout),
                memory_size=memory,
                reserved_concurrent_executions=reserved,
                environment=env,
                log_group=groups[kind],
            )
            # The function must not start before its rights exist.
            fn.node.add_dependency(roles[kind])
            return fn

        api_fn = function("api", "api_handler", limits.API_LAMBDA_TIMEOUT_S, 256, base_env)
        analysis_env = {
            **base_env,
            "MODEL_ID": settings.model_id,
            "KNOWLEDGE_BASE_ID": knowledge_base.attr_knowledge_base_id,
            "GUARDRAIL_ID": guardrail.attr_guardrail_id,
            "GUARDRAIL_VERSION": guardrail_version.attr_version,
            "GUIDE_PATH": "/var/task/data/waste-guide.csv",
            "POINTS_PATH": "/var/task/data/collection-points.csv",
            "MIN_SCORE": str(settings.min_score),
        }
        if settings.prices:
            analysis_env["PRICE_INPUT"] = str(settings.prices[0])
            analysis_env["PRICE_OUTPUT"] = str(settings.prices[1])
        analysis_fn = function(
            "analysis",
            "analysis_handler",
            limits.ANALYSIS_LAMBDA_TIMEOUT_S,
            1024,
            analysis_env,
            reserved=settings.reserved_concurrency,
        )
        failure_fn = function(
            "analysis-failure", "failure_handler", 10, 256, {"TABLE_NAME": table.table_name}
        )
        brake_fn = function(
            "brake", "brake_handler", 10, 128, {"ANALYSIS_FUNCTION": names["analysis"]}
        )
        # No retry: a second run would cost a second model call. Failures end the job instead.
        # CDK grants the analysis role the right to invoke the failure function.
        analysis_fn.configure_async_invoke(
            retry_attempts=0,
            max_event_age=cdk.Duration.seconds(limits.APP_WAIT_S * 2),
            on_failure=destinations.LambdaDestination(failure_fn),
        )

        # --- API -------------------------------------------------------------------------------
        api = apigw.HttpApi(self, "api", create_default_stage=False)
        authorizer = authorizers.HttpJwtAuthorizer(
            "cognito",
            f"https://cognito-idp.{region}.amazonaws.com/{users.user_pool_id}",
            jwt_audience=[app_client.user_pool_client_id],
        )
        integration = integrations.HttpLambdaIntegration(
            "api-lambda",
            api_fn,
            payload_format_version=apigw.PayloadFormatVersion.VERSION_2_0,
            timeout=cdk.Duration.seconds(limits.API_LAMBDA_TIMEOUT_S + 2),
        )
        for method, path in (
            (apigw.HttpMethod.POST, "/api/upload-target"),
            (apigw.HttpMethod.POST, "/api/analysis"),
            (apigw.HttpMethod.GET, "/api/analysis/{id}"),
            (apigw.HttpMethod.POST, "/api/decision"),
        ):
            api.add_routes(
                path=path, methods=[method], integration=integration, authorizer=authorizer
            )
        apigw.HttpStage(
            self,
            "default-stage",
            http_api=api,
            stage_name="$default",
            auto_deploy=True,
            throttle=apigw.ThrottleSettings(
                burst_limit=settings.api_burst, rate_limit=settings.api_rate
            ),
        )

        # --- App delivery ----------------------------------------------------------------------
        csp = "; ".join(
            [
                "default-src 'self'",
                "img-src 'self' blob:",
                f"connect-src 'self' {photos_host}",
                "object-src 'none'",
                "base-uri 'none'",
                "form-action 'none'",
                "frame-ancestors 'none'",
            ]
        )
        cf = cloudfront
        headers = cf.ResponseHeadersPolicy(
            self,
            "security-headers",
            security_headers_behavior=cf.ResponseSecurityHeadersBehavior(
                content_security_policy=cf.ResponseHeadersContentSecurityPolicy(
                    content_security_policy=csp, override=True
                ),
                strict_transport_security=cf.ResponseHeadersStrictTransportSecurity(
                    access_control_max_age=cdk.Duration.days(730),
                    include_subdomains=True,
                    override=True,
                ),
                content_type_options=cf.ResponseHeadersContentTypeOptions(override=True),
                frame_options=cf.ResponseHeadersFrameOptions(
                    frame_option=cf.HeadersFrameOption.DENY, override=True
                ),
                referrer_policy=cf.ResponseHeadersReferrerPolicy(
                    referrer_policy=cf.HeadersReferrerPolicy.NO_REFERRER, override=True
                ),
            ),
        )
        api_domain = cdk.Fn.select(2, cdk.Fn.split("/", api.api_endpoint))
        distribution = cf.Distribution(
            self,
            "app-distribution",
            default_root_object="index.html",
            price_class=cf.PriceClass.PRICE_CLASS_100,
            # OAC plus a bucket policy that admits only this distribution, both from CDK.
            default_behavior=cf.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_control(app),
                viewer_protocol_policy=cf.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                cache_policy=cf.CachePolicy.CACHING_OPTIMIZED,
                response_headers_policy=headers,
            ),
            additional_behaviors={
                "/api/*": cf.BehaviorOptions(
                    origin=origins.HttpOrigin(
                        api_domain, protocol_policy=cf.OriginProtocolPolicy.HTTPS_ONLY
                    ),
                    viewer_protocol_policy=cf.ViewerProtocolPolicy.HTTPS_ONLY,
                    allowed_methods=cf.AllowedMethods.ALLOW_ALL,
                    cache_policy=cf.CachePolicy.CACHING_DISABLED,
                    # Forwards the Authorization header to API Gateway, but not the Host header.
                    origin_request_policy=cf.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
                    response_headers_policy=headers,
                )
            },
        )
        app_origin = f"https://{distribution.distribution_domain_name}"
        photos.add_cors_rule(
            allowed_methods=[s3.HttpMethods.POST], allowed_origins=[app_origin], max_age=300
        )

        # --- Cost brake ------------------------------------------------------------------------
        topic = sns.Topic(self, "cost-brake")
        topic.add_to_resource_policy(
            iam.PolicyStatement(
                sid="BudgetsAndAlarmsOnly",
                principals=[
                    iam.ServicePrincipal("budgets.amazonaws.com"),
                    iam.ServicePrincipal("cloudwatch.amazonaws.com"),
                ],
                actions=["SNS:Publish"],
                resources=[topic.topic_arn],
                conditions={"StringEquals": {"aws:SourceAccount": account}},
            )
        )
        topic.add_subscription(subscriptions.LambdaSubscription(brake_fn))
        if settings.alert_email:
            topic.add_subscription(subscriptions.EmailSubscription(settings.alert_email))
        to_brake = cloudwatch_actions.SnsAction(topic)
        tokens_alarm, analyses_alarm = brake.ALARMS
        cloudwatch.Alarm(
            self,
            "tokens-per-hour",
            alarm_name=tokens_alarm,  # fixed, so `minus-eins release-brake` finds it
            metric=cloudwatch.Metric(
                namespace=telemetry.NAMESPACE,
                metric_name="InputTokens",
                dimensions_map={"Function": telemetry.ANALYSIS},
                statistic="Sum",
                period=cdk.Duration.hours(1),
            ),
            threshold=settings.hourly_token_alarm,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        ).add_alarm_action(to_brake)
        cloudwatch.Alarm(
            self,
            "analyses-per-hour",
            alarm_name=analyses_alarm,
            metric=analysis_fn.metric_invocations(statistic="Sum", period=cdk.Duration.hours(1)),
            threshold=settings.hourly_analysis_alarm,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        ).add_alarm_action(to_brake)

        # Not the budget of stage 1 (created by hand with the CLI): its own name, so both exist.
        bd = budgets.CfnBudget
        budget = bd(
            self,
            "monthly",
            budget=bd.BudgetDataProperty(
                budget_name=brake.BRAKE_BUDGET,
                budget_type="COST",
                time_unit="MONTHLY",
                budget_limit=bd.SpendProperty(amount=settings.monthly_budget_usd, unit="USD"),
            ),
            # One notification per step: each reaches the brake Lambda and the mail once a month.
            notifications_with_subscribers=[
                bd.NotificationWithSubscribersProperty(
                    notification=bd.NotificationProperty(
                        comparison_operator="GREATER_THAN",
                        notification_type="ACTUAL",
                        threshold=step,
                        threshold_type="PERCENTAGE",
                    ),
                    subscribers=[
                        bd.SubscriberProperty(address=topic.topic_arn, subscription_type="SNS")
                    ],
                )
                for step in settings.brake_steps
            ],
        )
        # Second lock, without our code: at each step the budget itself denies Bedrock to the
        # analysis. Free: the first two budgets with actions cost nothing, however many actions.
        deny_bedrock = iam.ManagedPolicy(
            self,
            "deny-bedrock",
            statements=[
                iam.PolicyStatement(effect=iam.Effect.DENY, actions=["bedrock:*"], resources=["*"])
            ],
        )
        budget_role = service_role(
            self,
            "budget-action-role",
            "budgets.amazonaws.com",
            f"arn:aws:budgets::{account}:budget/{brake.BRAKE_BUDGET}",
        )
        budget_role.attach_inline_policy(
            iam.Policy(
                self,
                "budget-action-access",
                statements=[
                    # Without this condition the role could attach any policy, even
                    # AdministratorAccess, to the analysis: a way to more rights.
                    allow(
                        ["iam:AttachRolePolicy", "iam:DetachRolePolicy"],
                        [roles["analysis"].role_arn],
                        ArnEquals={"iam:PolicyARN": deny_bedrock.managed_policy_arn},
                    )
                ],
            )
        )
        ba = budgets.CfnBudgetsAction
        for step in settings.brake_steps:
            action = ba(
                self,
                f"deny-bedrock-at-{step}",
                budget_name=brake.BRAKE_BUDGET,
                action_type="APPLY_IAM_POLICY",
                approval_model="AUTOMATIC",
                notification_type="ACTUAL",
                execution_role_arn=budget_role.role_arn,
                action_threshold=ba.ActionThresholdProperty(type="PERCENTAGE", value=step),
                definition=ba.DefinitionProperty(
                    iam_action_definition=ba.IamActionDefinitionProperty(
                        policy_arn=deny_bedrock.managed_policy_arn,
                        roles=[roles["analysis"].role_name],
                    )
                ),
                subscribers=[ba.SubscriberProperty(address=topic.topic_arn, type="SNS")],
            )
            action.node.add_dependency(budget)  # the name alone is no reference

        outputs = {
            "AppUrl": app_origin,
            "ApiEndpoint": api.api_endpoint,
            "UserPoolId": users.user_pool_id,
            "AppClientId": app_client.user_pool_client_id,
            "KnowledgeBaseId": knowledge_base.attr_knowledge_base_id,
            "DataSourceId": data_source.attr_data_source_id,
            "DocumentsBucket": documents.bucket_name,
            "AppBucket": app.bucket_name,
            "PhotosBucket": photos.bucket_name,
            "Table": table.table_name,
            "GuardrailId": guardrail.attr_guardrail_id,
            "GuardrailVersion": guardrail_version.attr_version,
        }
        for name, value in outputs.items():
            cdk.CfnOutput(self, name, value=value)
