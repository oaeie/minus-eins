"""All AWS resources of Minus Eins (stages 2 to 4), in one Pulumi program.

`build(settings)` creates everything; `__main__.py` reads the settings from the stack
configuration (`Pulumi.<stack>.yaml`, not in Git). Account number and e-mail address come from
there or from AWS at runtime, never from this file. Unit tests run it with Pulumi mocks.

Idle cost, as of 2026-12 (prices via aws-knowledge): practically 0 $. Lambda, API Gateway,
DynamoDB on demand, CloudFront, SNS, Budgets (two action budgets free) and Cognito Lite
(10,000 MAU free) cost only when used. Stored data (a few hundred small S3 objects, ~200
vectors, logs for 14 days) is far below one cent a month. Costs arise per analysis: Bedrock
tokens, Retrieve, Guardrail text units, and once per sync: embeddings of ~200 short entries.
"""

import json
from dataclasses import dataclass, field
from typing import Any

import pulumi
import pulumi_aws as aws
import pulumi_aws_native as aws_native

from minus_eins.backend import brake, limits, telemetry
from minus_eins.backend.photos import UPLOAD_PREFIX

EMBEDDING_MODEL = "amazon.titan-embed-text-v2:0"
EMBEDDING_DIMENSIONS = 1024
RUNTIME = "python3.14"
ARCHITECTURE = "arm64"  # Graviton: cheaper per millisecond than x86
LOG_RETENTION_DAYS = 14
MAX_ACTIONS_PER_BUDGET = 10  # AWS Budgets quota


@dataclass
class Settings:
    region: str
    model_id: str  # an EU inference profile, e.g. eu.amazon.nova-2-lite-v1:0
    lambda_package: str  # folder built by infra/build-lambda.sh
    app_folder: str | None = None  # app/dist, uploaded by the deploy step, not by Pulumi
    monthly_budget_usd: float = 10.0
    # Percent of the budget at which Bedrock is denied. A reversed step stays off for the rest
    # of the month, so the next step limits what a release lets through.
    brake_steps: tuple[int, ...] = (100, 200, 300)
    # Required by __main__.py (stack configuration, as a secret); optional only for tests.
    alert_email: pulumi.Input[str] | None = None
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


def policy(*statements: dict[str, Any]) -> str:
    return json.dumps({"Version": "2012-10-17", "Statement": list(statements)})


def allow(actions: list[str], resources: list[Any], **condition: Any) -> dict[str, Any]:
    statement: dict[str, Any] = {"Effect": "Allow", "Action": actions, "Resource": resources}
    if condition:
        statement["Condition"] = condition
    return statement


def service_role(
    name: str,
    service: str,
    account: pulumi.Input[str] | None = None,
    source_arn: pulumi.Input[str] | None = None,
) -> aws.iam.Role:
    """A role only this AWS service may assume.

    With `account` and `source_arn`: only for this account and these resources (confused
    deputy), as the Bedrock and Budgets docs show it. Lambda execution roles stay without
    conditions, exactly as the Lambda docs show them: there they would only risk that Lambda
    can no longer assume the role, because a function's role is already bound to it.
    """
    statement: dict[str, Any] = {
        "Effect": "Allow",
        "Principal": {"Service": service},
        "Action": "sts:AssumeRole",
    }
    if account is not None and source_arn is not None:
        statement["Condition"] = {
            "StringEquals": {"aws:SourceAccount": account},
            "ArnLike": {"aws:SourceArn": source_arn},
        }
    return aws.iam.Role(
        name,
        assume_role_policy=pulumi.Output.json_dumps(
            {"Version": "2012-10-17", "Statement": [statement]}
        ),
    )


def private_bucket(name: str, *, expire_days: int | None = None) -> aws.s3.Bucket:
    """No public access, SSE-S3, TLS only, no versioning (deleted photos must be gone)."""
    bucket = aws.s3.Bucket(name, force_destroy=True)
    aws.s3.BucketPublicAccessBlock(
        f"{name}-public-access",
        bucket=bucket.id,
        block_public_acls=True,
        block_public_policy=True,
        ignore_public_acls=True,
        restrict_public_buckets=True,
    )
    aws.s3.BucketOwnershipControls(
        f"{name}-ownership",
        bucket=bucket.id,
        rule=aws.s3.BucketOwnershipControlsRuleArgs(object_ownership="BucketOwnerEnforced"),
    )
    aws.s3.BucketServerSideEncryptionConfiguration(
        f"{name}-encryption",
        bucket=bucket.id,
        rules=[
            aws.s3.BucketServerSideEncryptionConfigurationRuleArgs(
                apply_server_side_encryption_by_default=aws.s3.BucketServerSideEncryptionConfigurationRuleApplyServerSideEncryptionByDefaultArgs(
                    sse_algorithm="AES256"
                )
            )
        ],
    )
    if expire_days is not None:
        aws.s3.BucketLifecycleConfiguration(
            f"{name}-lifecycle",
            bucket=bucket.id,
            rules=[
                aws.s3.BucketLifecycleConfigurationRuleArgs(
                    id="photos-expire",
                    status="Enabled",
                    filter=aws.s3.BucketLifecycleConfigurationRuleFilterArgs(
                        prefix=f"{UPLOAD_PREFIX}/"
                    ),
                    expiration=aws.s3.BucketLifecycleConfigurationRuleExpirationArgs(
                        days=expire_days
                    ),
                    abort_incomplete_multipart_upload=aws.s3.BucketLifecycleConfigurationRuleAbortIncompleteMultipartUploadArgs(
                        days_after_initiation=1
                    ),
                )
            ],
        )
    return bucket


def tls_only(bucket: aws.s3.Bucket) -> dict[str, Any]:
    return {
        "Sid": "TlsOnly",
        "Effect": "Deny",
        "Principal": "*",
        "Action": "s3:*",
        "Resource": [bucket.arn, pulumi.Output.concat(bucket.arn, "/*")],
        "Condition": {"Bool": {"aws:SecureTransport": "false"}},
    }


def bucket_policy(name: str, bucket: aws.s3.Bucket, *extra: dict[str, Any]) -> None:
    statements = [tls_only(bucket), *extra]
    aws.s3.BucketPolicy(
        f"{name}-policy",
        bucket=bucket.id,
        policy=pulumi.Output.json_dumps({"Version": "2012-10-17", "Statement": statements}),
    )


def log_group(name: str) -> aws.cloudwatch.LogGroup:
    return aws.cloudwatch.LogGroup(
        f"{name}-logs", name=f"/aws/lambda/{name}", retention_in_days=LOG_RETENTION_DAYS
    )


def logs_statement(group: aws.cloudwatch.LogGroup) -> dict[str, Any]:
    return allow(
        ["logs:CreateLogStream", "logs:PutLogEvents"], [pulumi.Output.concat(group.arn, ":*")]
    )


@dataclass
class Code:
    """The package in S3: zipped it is close to the 50 MB limit of a direct upload."""

    bucket: pulumi.Output[str]
    key: pulumi.Output[str]
    version: pulumi.Output[str]


def function(
    name: str,
    *,
    handler: str,
    role: aws.iam.Role,
    group: aws.cloudwatch.LogGroup,
    code: Code,
    timeout: int,
    memory: int,
    env: dict[str, pulumi.Input[str]],
    reserved: int | None = None,
) -> aws.lambda_.Function:
    return aws.lambda_.Function(
        name,
        name=name,
        runtime=RUNTIME,
        architectures=[ARCHITECTURE],
        handler=handler,
        role=role.arn,
        s3_bucket=code.bucket,
        s3_key=code.key,
        s3_object_version=code.version,
        timeout=timeout,
        memory_size=memory,
        reserved_concurrent_executions=reserved,
        environment=aws.lambda_.FunctionEnvironmentArgs(variables=env),
        logging_config=aws.lambda_.FunctionLoggingConfigArgs(
            log_format="Text", log_group=group.name
        ),
    )


# --- The stack ---------------------------------------------------------------------------------


def build(settings: Settings) -> dict[str, pulumi.Output[Any]]:
    settings.check()
    region = settings.region
    account = aws.get_caller_identity_output().account_id

    # --- Storage --------------------------------------------------------------------------------
    photos = private_bucket("photos", expire_days=limits.PHOTO_EXPIRATION_DAYS)
    documents = private_bucket("documents")
    app = private_bucket("app")
    # Versioned on purpose: Lambda pins an object version, and a deploy must not swap the code
    # under a running function. Only code lives here, no personal data.
    artifacts = private_bucket("artifacts")
    aws.s3.BucketVersioning(
        "artifacts-versioning",
        bucket=artifacts.id,
        versioning_configuration=aws.s3.BucketVersioningVersioningConfigurationArgs(
            status="Enabled"
        ),
    )
    package = aws.s3.BucketObjectv2(
        "lambda-package",
        bucket=artifacts.id,
        key="lambda.zip",
        source=pulumi.FileArchive(settings.lambda_package),
    )
    code = Code(bucket=artifacts.bucket, key=package.key, version=package.version_id)

    table = aws.dynamodb.Table(
        "analyses",
        billing_mode="PAY_PER_REQUEST",
        hash_key="owner",
        range_key="id",
        attributes=[
            aws.dynamodb.TableAttributeArgs(name="owner", type="S"),
            aws.dynamodb.TableAttributeArgs(name="id", type="S"),
        ],
        ttl=aws.dynamodb.TableTtlArgs(attribute_name="expires_at", enabled=True),
    )

    # --- Knowledge base (stage 2) ---------------------------------------------------------------
    vectors = aws_native.s3vectors.VectorBucket("vectors")
    index = aws_native.s3vectors.Index(
        "rules",
        vector_bucket_arn=vectors.vector_bucket_arn,
        data_type=aws_native.s3vectors.IndexDataType.FLOAT32,
        dimension=EMBEDDING_DIMENSIONS,
        distance_metric=aws_native.s3vectors.IndexDistanceMetric.COSINE,
        # Cannot be changed later: the chunk text is not filterable, so it does not count
        # against the small filterable metadata limit.
        metadata_configuration=aws_native.s3vectors.IndexMetadataConfigurationArgs(
            non_filterable_metadata_keys=["AMAZON_BEDROCK_TEXT"]
        ),
    )
    embedding_arn = f"arn:aws:bedrock:{region}::foundation-model/{EMBEDDING_MODEL}"
    kb_role = service_role(
        "knowledge-base-role",
        "bedrock.amazonaws.com",
        account,
        pulumi.Output.concat("arn:aws:bedrock:", region, ":", account, ":knowledge-base/*"),
    )
    aws.iam.RolePolicy(
        "knowledge-base-access",
        role=kb_role.id,
        policy=pulumi.Output.json_dumps(
            {
                "Version": "2012-10-17",
                "Statement": [
                    allow(["bedrock:InvokeModel"], [embedding_arn]),
                    # Only our own bucket, even if a bucket of that name changes hands.
                    allow(
                        ["s3:ListBucket"],
                        [documents.arn],
                        StringEquals={"aws:ResourceAccount": account},
                    ),
                    allow(
                        ["s3:GetObject"],
                        [pulumi.Output.concat(documents.arn, "/*")],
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
                        [index.index_arn],
                    ),
                ],
            }
        ),
    )
    knowledge_base = aws.bedrock.AgentKnowledgeBase(
        "rules",
        name="minus-eins-rules",
        role_arn=kb_role.arn,
        knowledge_base_configuration=aws.bedrock.AgentKnowledgeBaseKnowledgeBaseConfigurationArgs(
            type="VECTOR",
            vector_knowledge_base_configuration=aws.bedrock.AgentKnowledgeBaseKnowledgeBaseConfigurationVectorKnowledgeBaseConfigurationArgs(
                embedding_model_arn=embedding_arn,
                embedding_model_configuration=aws.bedrock.AgentKnowledgeBaseKnowledgeBaseConfigurationVectorKnowledgeBaseConfigurationEmbeddingModelConfigurationArgs(
                    bedrock_embedding_model_configuration=aws.bedrock.AgentKnowledgeBaseKnowledgeBaseConfigurationVectorKnowledgeBaseConfigurationEmbeddingModelConfigurationBedrockEmbeddingModelConfigurationArgs(
                        dimensions=EMBEDDING_DIMENSIONS, embedding_data_type="FLOAT32"
                    )
                ),
            ),
        ),
        storage_configuration=aws.bedrock.AgentKnowledgeBaseStorageConfigurationArgs(
            type="S3_VECTORS",
            s3_vectors_configuration=aws.bedrock.AgentKnowledgeBaseStorageConfigurationS3VectorsConfigurationArgs(
                index_arn=index.index_arn
            ),
        ),
    )
    data_source = aws.bedrock.AgentDataSource(
        "waste-guide",
        name="waste-guide",
        knowledge_base_id=knowledge_base.id,
        data_source_configuration=aws.bedrock.AgentDataSourceDataSourceConfigurationArgs(
            type="S3",
            s3_configuration=aws.bedrock.AgentDataSourceDataSourceConfigurationS3ConfigurationArgs(
                bucket_arn=documents.arn
            ),
        ),
        # One document per entry already: splitting would only separate type from route.
        vector_ingestion_configuration=aws.bedrock.AgentDataSourceVectorIngestionConfigurationArgs(
            chunking_configuration=aws.bedrock.AgentDataSourceVectorIngestionConfigurationChunkingConfigurationArgs(
                chunking_strategy="NONE"
            )
        ),
    )

    # --- Guardrail (stage 3): on search hits; a fixed version, never DRAFT ----------------------
    guardrail = aws.bedrock.Guardrail(
        "guardrail",
        name="minus-eins",
        blocked_input_messaging="Diese Eingabe kann ich nicht verarbeiten.",
        blocked_outputs_messaging="Dazu kann ich nichts vorschlagen.",
        content_policy_config=aws.bedrock.GuardrailContentPolicyConfigArgs(
            filters_configs=[
                # A prompt attack only exists in input; the output strength must be NONE.
                aws.bedrock.GuardrailContentPolicyConfigFiltersConfigArgs(
                    type="PROMPT_ATTACK", input_strength="HIGH", output_strength="NONE"
                ),
                *[
                    aws.bedrock.GuardrailContentPolicyConfigFiltersConfigArgs(
                        type=kind, input_strength="MEDIUM", output_strength="MEDIUM"
                    )
                    for kind in ("HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT")
                ],
            ]
        ),
    )
    guardrail_version = aws.bedrock.GuardrailVersion(
        "guardrail-version", guardrail_arn=guardrail.guardrail_arn, description="v1"
    )

    # --- Identity: one user, no sign-up ---------------------------------------------------------
    users = aws.cognito.UserPool(
        "users",
        user_pool_tier="LITE",
        deletion_protection="INACTIVE",  # the whole stack must be removable
        admin_create_user_config=aws.cognito.UserPoolAdminCreateUserConfigArgs(
            allow_admin_create_user_only=True
        ),
        password_policy=aws.cognito.UserPoolPasswordPolicyArgs(
            minimum_length=14,
            require_lowercase=True,
            require_uppercase=True,
            require_numbers=True,
            require_symbols=False,
            temporary_password_validity_days=1,
        ),
    )
    app_client = aws.cognito.UserPoolClient(
        "app-client",
        user_pool_id=users.id,
        generate_secret=False,  # a browser cannot keep a secret
        explicit_auth_flows=["ALLOW_USER_SRP_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"],
        prevent_user_existence_errors="ENABLED",
        access_token_validity=1,
        id_token_validity=1,
        refresh_token_validity=7,
    )

    # --- Lambdas --------------------------------------------------------------------------------
    names = {
        kind: f"minus-eins-{kind}" for kind in ("api", "analysis", "analysis-failure", "brake")
    }
    assert names["analysis"] == brake.ANALYSIS_FUNCTION
    groups = {kind: log_group(name) for kind, name in names.items()}
    roles = {kind: service_role(f"{kind}-role", "lambda.amazonaws.com") for kind in names}
    function_arn = {
        kind: pulumi.Output.concat("arn:aws:lambda:", region, ":", account, ":function:", name)
        for kind, name in names.items()
    }
    profile_arn = pulumi.Output.concat(
        "arn:aws:bedrock:", region, ":", account, ":inference-profile/", settings.model_id
    )
    base_model = settings.model_id.removeprefix("eu.")
    guide_env = {
        "TABLE_NAME": table.name,
        "PHOTO_BUCKET": photos.bucket,
        "ANALYSIS_FUNCTION": names["analysis"],
    }

    aws.iam.RolePolicy(
        "api-access",
        role=roles["api"].id,
        policy=pulumi.Output.json_dumps(
            {
                "Version": "2012-10-17",
                "Statement": [
                    logs_statement(groups["api"]),
                    allow(
                        ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], [table.arn]
                    ),
                    # The presigned POST is signed with this role: it may only write photos.
                    allow(
                        ["s3:PutObject"],
                        [pulumi.Output.concat(photos.arn, f"/{UPLOAD_PREFIX}/*")],
                    ),
                    allow(["lambda:InvokeFunction"], [function_arn["analysis"]]),
                ],
            }
        ),
    )
    aws.iam.RolePolicy(
        "analysis-access",
        role=roles["analysis"].id,
        policy=pulumi.Output.json_dumps(
            {
                "Version": "2012-10-17",
                "Statement": [
                    logs_statement(groups["analysis"]),
                    allow(["dynamodb:GetItem", "dynamodb:UpdateItem"], [table.arn]),
                    allow(
                        ["s3:GetObject", "s3:DeleteObject"],
                        [pulumi.Output.concat(photos.arn, f"/{UPLOAD_PREFIX}/*")],
                    ),
                    # Converse for recognition, ConverseStream for the agent: the EU profile only.
                    allow(
                        ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                        [profile_arn],
                    ),
                    allow(
                        ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                        [f"arn:aws:bedrock:eu-*::foundation-model/{base_model}"],
                        StringLike={"bedrock:InferenceProfileArn": profile_arn},
                    ),
                    allow(["bedrock:Retrieve"], [knowledge_base.arn]),
                    allow(["bedrock:ApplyGuardrail"], [guardrail.guardrail_arn]),
                    # The on-failure destination is invoked with this role.
                    allow(["lambda:InvokeFunction"], [function_arn["analysis-failure"]]),
                ],
            }
        ),
    )
    aws.iam.RolePolicy(
        "failure-access",
        role=roles["analysis-failure"].id,
        policy=pulumi.Output.json_dumps(
            {
                "Version": "2012-10-17",
                "Statement": [
                    logs_statement(groups["analysis-failure"]),
                    allow(["dynamodb:GetItem", "dynamodb:UpdateItem"], [table.arn]),
                ],
            }
        ),
    )
    aws.iam.RolePolicy(
        "brake-access",
        role=roles["brake"].id,
        policy=pulumi.Output.json_dumps(
            {
                "Version": "2012-10-17",
                "Statement": [
                    logs_statement(groups["brake"]),
                    allow(["lambda:PutFunctionConcurrency"], [function_arn["analysis"]]),
                ],
            }
        ),
    )

    handler = "minus_eins.backend.entry"
    api_fn = function(
        names["api"],
        handler=f"{handler}.api_handler",
        role=roles["api"],
        group=groups["api"],
        code=code,
        timeout=limits.API_LAMBDA_TIMEOUT_S,
        memory=256,
        env=guide_env,
    )
    analysis_env: dict[str, pulumi.Input[str]] = {
        **guide_env,
        "MODEL_ID": settings.model_id,
        "KNOWLEDGE_BASE_ID": knowledge_base.id,
        "GUARDRAIL_ID": guardrail.guardrail_id,
        "GUARDRAIL_VERSION": guardrail_version.version,
        "GUIDE_PATH": "/var/task/data/waste-guide.csv",
        "POINTS_PATH": "/var/task/data/collection-points.csv",
        "MIN_SCORE": str(settings.min_score),
    }
    if settings.prices:
        analysis_env["PRICE_INPUT"] = str(settings.prices[0])
        analysis_env["PRICE_OUTPUT"] = str(settings.prices[1])
    analysis_fn = function(
        names["analysis"],
        handler=f"{handler}.analysis_handler",
        role=roles["analysis"],
        group=groups["analysis"],
        code=code,
        timeout=limits.ANALYSIS_LAMBDA_TIMEOUT_S,
        memory=1024,
        env=analysis_env,
        reserved=settings.reserved_concurrency,
    )
    failure_fn = function(
        names["analysis-failure"],
        handler=f"{handler}.failure_handler",
        role=roles["analysis-failure"],
        group=groups["analysis-failure"],
        code=code,
        timeout=10,
        memory=256,
        env={"TABLE_NAME": table.name},
    )
    brake_fn = function(
        names["brake"],
        handler=f"{handler}.brake_handler",
        role=roles["brake"],
        group=groups["brake"],
        code=code,
        timeout=10,
        memory=128,
        env={"ANALYSIS_FUNCTION": names["analysis"]},
    )
    # No retry: a second run would cost a second model call. Failures end the job instead.
    aws.lambda_.FunctionEventInvokeConfig(
        "analysis-async",
        function_name=analysis_fn.name,
        maximum_retry_attempts=0,
        maximum_event_age_in_seconds=limits.APP_WAIT_S * 2,
        destination_config=aws.lambda_.FunctionEventInvokeConfigDestinationConfigArgs(
            on_failure=aws.lambda_.FunctionEventInvokeConfigDestinationConfigOnFailureArgs(
                destination=failure_fn.arn
            )
        ),
    )

    # --- API ------------------------------------------------------------------------------------
    api = aws.apigatewayv2.Api("api", protocol_type="HTTP")
    authorizer = aws.apigatewayv2.Authorizer(
        "cognito",
        api_id=api.id,
        authorizer_type="JWT",
        identity_sources=["$request.header.Authorization"],
        jwt_configuration=aws.apigatewayv2.AuthorizerJwtConfigurationArgs(
            audiences=[app_client.id],
            issuer=pulumi.Output.concat(
                "https://cognito-idp.", region, ".amazonaws.com/", users.id
            ),
        ),
    )
    integration = aws.apigatewayv2.Integration(
        "api-lambda",
        api_id=api.id,
        integration_type="AWS_PROXY",
        integration_uri=api_fn.arn,
        payload_format_version="2.0",
        timeout_milliseconds=(limits.API_LAMBDA_TIMEOUT_S + 2) * 1000,
    )
    for route_key in (
        "POST /api/upload-target",
        "POST /api/analysis",
        "GET /api/analysis/{id}",
        "POST /api/decision",
    ):
        aws.apigatewayv2.Route(
            "route-" + route_key.lower().replace(" ", "-").replace("/", "-").strip("-"),
            api_id=api.id,
            route_key=route_key,
            target=pulumi.Output.concat("integrations/", integration.id),
            authorization_type="JWT",
            authorizer_id=authorizer.id,
        )
    aws.apigatewayv2.Stage(
        "default",
        api_id=api.id,
        name="$default",
        auto_deploy=True,
        default_route_settings=aws.apigatewayv2.StageDefaultRouteSettingsArgs(
            throttling_burst_limit=settings.api_burst,
            throttling_rate_limit=settings.api_rate,
        ),
    )
    aws.lambda_.Permission(
        "api-invoke",
        action="lambda:InvokeFunction",
        function=api_fn.name,
        principal="apigateway.amazonaws.com",
        source_arn=pulumi.Output.concat(api.execution_arn, "/*/*"),
    )

    # --- App delivery ---------------------------------------------------------------------------
    oac = aws.cloudfront.OriginAccessControl(
        "app-oac",
        origin_access_control_origin_type="s3",
        signing_behavior="always",
        signing_protocol="sigv4",
    )
    upload_origin = pulumi.Output.concat("https://", photos.bucket_regional_domain_name)
    csp = upload_origin.apply(
        lambda origin: "; ".join(
            [
                "default-src 'self'",
                "img-src 'self' blob:",
                f"connect-src 'self' {origin}",
                "object-src 'none'",
                "base-uri 'none'",
                "form-action 'none'",
                "frame-ancestors 'none'",
            ]
        )
    )
    S = aws.cloudfront  # noqa: N806 - short alias for the long argument classes
    headers = S.ResponseHeadersPolicy(
        "security-headers",
        security_headers_config=S.ResponseHeadersPolicySecurityHeadersConfigArgs(
            content_security_policy=S.ResponseHeadersPolicySecurityHeadersConfigContentSecurityPolicyArgs(
                content_security_policy=csp, override=True
            ),
            strict_transport_security=S.ResponseHeadersPolicySecurityHeadersConfigStrictTransportSecurityArgs(
                access_control_max_age_sec=63_072_000, include_subdomains=True, override=True
            ),
            content_type_options=S.ResponseHeadersPolicySecurityHeadersConfigContentTypeOptionsArgs(
                override=True
            ),
            frame_options=S.ResponseHeadersPolicySecurityHeadersConfigFrameOptionsArgs(
                frame_option="DENY", override=True
            ),
            referrer_policy=S.ResponseHeadersPolicySecurityHeadersConfigReferrerPolicyArgs(
                referrer_policy="no-referrer", override=True
            ),
        ),
    )
    no_cache = S.get_cache_policy_output(name="Managed-CachingDisabled")
    optimized = S.get_cache_policy_output(name="Managed-CachingOptimized")
    # Forwards the Authorization header to API Gateway, but not the Host header.
    all_but_host = S.get_origin_request_policy_output(name="Managed-AllViewerExceptHostHeader")
    api_domain = api.api_endpoint.apply(lambda url: url.removeprefix("https://"))
    distribution = S.Distribution(
        "app",
        enabled=True,
        default_root_object="index.html",
        price_class="PriceClass_100",
        origins=[
            S.DistributionOriginArgs(
                origin_id="app",
                domain_name=app.bucket_regional_domain_name,
                origin_access_control_id=oac.id,
            ),
            S.DistributionOriginArgs(
                origin_id="api",
                domain_name=api_domain,
                custom_origin_config=S.DistributionOriginCustomOriginConfigArgs(
                    http_port=80,
                    https_port=443,
                    origin_protocol_policy="https-only",
                    origin_ssl_protocols=["TLSv1.2"],
                ),
            ),
        ],
        default_cache_behavior=S.DistributionDefaultCacheBehaviorArgs(
            target_origin_id="app",
            viewer_protocol_policy="redirect-to-https",
            allowed_methods=["GET", "HEAD"],
            cached_methods=["GET", "HEAD"],
            cache_policy_id=optimized.apply(lambda p: p.id or ""),
            response_headers_policy_id=headers.id,
            compress=True,
        ),
        ordered_cache_behaviors=[
            S.DistributionOrderedCacheBehaviorArgs(
                path_pattern="/api/*",
                target_origin_id="api",
                viewer_protocol_policy="https-only",
                allowed_methods=["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"],
                cached_methods=["GET", "HEAD"],
                cache_policy_id=no_cache.apply(lambda p: p.id or ""),
                origin_request_policy_id=all_but_host.apply(lambda p: p.id or ""),
                response_headers_policy_id=headers.id,
            )
        ],
        restrictions=S.DistributionRestrictionsArgs(
            geo_restriction=S.DistributionRestrictionsGeoRestrictionArgs(restriction_type="none")
        ),
        viewer_certificate=S.DistributionViewerCertificateArgs(cloudfront_default_certificate=True),
    )
    app_origin = pulumi.Output.concat("https://", distribution.domain_name)
    bucket_policy(
        "app",
        app,
        {
            "Sid": "CloudFrontOnly",
            "Effect": "Allow",
            "Principal": {"Service": "cloudfront.amazonaws.com"},
            "Action": "s3:GetObject",
            "Resource": pulumi.Output.concat(app.arn, "/*"),
            "Condition": {"StringEquals": {"AWS:SourceArn": distribution.arn}},
        },
    )
    bucket_policy("photos", photos)
    bucket_policy("documents", documents)
    bucket_policy("artifacts", artifacts)
    aws.s3.BucketCorsConfiguration(
        "photos-cors",
        bucket=photos.id,
        cors_rules=[
            aws.s3.BucketCorsConfigurationCorsRuleArgs(
                allowed_methods=["POST"], allowed_origins=[app_origin], max_age_seconds=300
            )
        ],
    )

    # --- Cost brake -----------------------------------------------------------------------------
    topic = aws.sns.Topic("cost-brake")
    aws.sns.TopicPolicy(
        "cost-brake-publishers",
        arn=topic.arn,
        policy=pulumi.Output.json_dumps(
            {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Sid": "BudgetsAndAlarmsOnly",
                        "Effect": "Allow",
                        "Principal": {
                            "Service": ["budgets.amazonaws.com", "cloudwatch.amazonaws.com"]
                        },
                        "Action": "SNS:Publish",
                        "Resource": topic.arn,
                        "Condition": {"StringEquals": {"aws:SourceAccount": account}},
                    }
                ],
            }
        ),
    )
    aws.sns.TopicSubscription(
        "cost-brake-lambda", topic=topic.arn, protocol="lambda", endpoint=brake_fn.arn
    )
    aws.lambda_.Permission(
        "cost-brake-invoke",
        action="lambda:InvokeFunction",
        function=brake_fn.name,
        principal="sns.amazonaws.com",
        source_arn=topic.arn,
    )
    if settings.alert_email:
        aws.sns.TopicSubscription(
            "cost-brake-mail", topic=topic.arn, protocol="email", endpoint=settings.alert_email
        )
    tokens_alarm, analyses_alarm = brake.ALARMS
    aws.cloudwatch.MetricAlarm(
        "tokens-per-hour",
        name=tokens_alarm,  # fixed, so `minus-eins release-brake` finds it
        namespace=telemetry.NAMESPACE,
        metric_name="InputTokens",
        dimensions={"Function": telemetry.ANALYSIS},
        statistic="Sum",
        period=3600,
        evaluation_periods=1,
        threshold=settings.hourly_token_alarm,
        comparison_operator="GreaterThanThreshold",
        treat_missing_data="notBreaching",
        alarm_actions=[topic.arn],
    )
    aws.cloudwatch.MetricAlarm(
        "analyses-per-hour",
        name=analyses_alarm,
        namespace="AWS/Lambda",
        metric_name="Invocations",
        dimensions={"FunctionName": analysis_fn.name},
        statistic="Sum",
        period=3600,
        evaluation_periods=1,
        threshold=settings.hourly_analysis_alarm,
        comparison_operator="GreaterThanThreshold",
        treat_missing_data="notBreaching",
        alarm_actions=[topic.arn],
    )
    # Not the budget of stage 1 (created by hand with the CLI): its own name, so both can exist.
    budget = aws.budgets.Budget(
        "monthly",
        name=brake.BRAKE_BUDGET,
        budget_type="COST",
        time_unit="MONTHLY",
        limit_amount=f"{settings.monthly_budget_usd:.2f}",
        limit_unit="USD",
        # One notification per step: each reaches the brake Lambda and the mail once a month.
        notifications=[
            aws.budgets.BudgetNotificationArgs(
                comparison_operator="GREATER_THAN",
                notification_type="ACTUAL",
                threshold=step,
                threshold_type="PERCENTAGE",
                subscriber_sns_topic_arns=[topic.arn],
            )
            for step in settings.brake_steps
        ],
    )
    # Second lock, without our code: at each step the budget itself denies Bedrock to the
    # analysis. Free: the first two budgets with actions cost nothing, however many actions.
    deny_bedrock = aws.iam.Policy(
        "deny-bedrock",
        policy=policy({"Effect": "Deny", "Action": ["bedrock:*"], "Resource": "*"}),
    )
    budget_role = service_role(
        "budget-action-role",
        "budgets.amazonaws.com",
        account,
        pulumi.Output.concat("arn:aws:budgets::", account, f":budget/{brake.BRAKE_BUDGET}"),
    )
    aws.iam.RolePolicy(
        "budget-action-access",
        role=budget_role.id,
        policy=pulumi.Output.json_dumps(
            {
                "Version": "2012-10-17",
                "Statement": [
                    # Without this condition the role could attach any policy, even
                    # AdministratorAccess, to the analysis: a way to more rights.
                    allow(
                        ["iam:AttachRolePolicy", "iam:DetachRolePolicy"],
                        [roles["analysis"].arn],
                        ArnEquals={"iam:PolicyARN": deny_bedrock.arn},
                    )
                ],
            }
        ),
    )
    for step in settings.brake_steps:
        aws.budgets.BudgetAction(
            f"deny-bedrock-at-{step}",
            budget_name=budget.name,
            action_type="APPLY_IAM_POLICY",
            approval_model="AUTOMATIC",
            notification_type="ACTUAL",
            execution_role_arn=budget_role.arn,
            action_threshold=aws.budgets.BudgetActionActionThresholdArgs(
                action_threshold_type="PERCENTAGE", action_threshold_value=step
            ),
            definition=aws.budgets.BudgetActionDefinitionArgs(
                iam_action_definition=aws.budgets.BudgetActionDefinitionIamActionDefinitionArgs(
                    policy_arn=deny_bedrock.arn, roles=[roles["analysis"].name]
                )
            ),
            subscribers=[
                aws.budgets.BudgetActionSubscriberArgs(address=topic.arn, subscription_type="SNS")
            ],
        )

    outputs: dict[str, pulumi.Output[Any]] = {
        "app_url": app_origin,
        "api_endpoint": api.api_endpoint,
        "user_pool_id": users.id,
        "app_client_id": app_client.id,
        "knowledge_base_id": knowledge_base.id,
        "data_source_id": data_source.data_source_id,
        "documents_bucket": documents.bucket,
        "app_bucket": app.bucket,
        "photos_bucket": photos.bucket,
        "table": table.name,
        "guardrail_id": guardrail.guardrail_id,
        "guardrail_version": guardrail_version.version,
    }
    for name, value in outputs.items():
        pulumi.export(name, value)
    return outputs
