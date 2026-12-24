"""The Pulumi program with mocks: which resources it would create, without AWS."""

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import pulumi
import pytest
from pulumi.runtime import rpc

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "infra"))

from minus_eins.backend import limits  # noqa: E402

ACCOUNT = "ACCOUNT_ID_TEST"


class Mocks(pulumi.runtime.Mocks):
    def __init__(self) -> None:
        self.resources: list[tuple[str, str, dict[str, Any]]] = []

    def new_resource(self, args: pulumi.runtime.MockResourceArgs) -> tuple[str, dict[str, Any]]:
        self.resources.append((args.typ, args.name, dict(args.inputs)))
        name = args.inputs.get("name", args.name)
        outputs = {
            **args.inputs,
            "arn": f"arn:aws:mock:eu-central-1:{ACCOUNT}:{args.typ}/{args.name}",
            "name": name,
            "bucket": f"{args.name}-bucket",
            "bucketRegionalDomainName": f"{args.name}.s3.eu-central-1.amazonaws.com",
            "indexArn": f"arn:aws:s3vectors:eu-central-1:{ACCOUNT}:bucket/v/index/{args.name}",
            "vectorBucketArn": f"arn:aws:s3vectors:eu-central-1:{ACCOUNT}:bucket/{args.name}",
            "guardrailArn": f"arn:aws:bedrock:eu-central-1:{ACCOUNT}:guardrail/{args.name}",
            "guardrailId": f"{args.name}-gid",
            "version": "1",
            "apiEndpoint": "https://abc.execute-api.eu-central-1.amazonaws.com",
            "executionArn": f"arn:aws:execute-api:eu-central-1:{ACCOUNT}:abc",
            "domainName": "d111.cloudfront.net",
            "dataSourceId": "DS12345678",
            "versionId": "v1",
        }
        return f"{args.name}-id", outputs

    def call(
        self, args: pulumi.runtime.MockCallArgs
    ) -> tuple[dict[str, Any], list[tuple[str, str]]]:
        if args.token == "aws:index/getCallerIdentity:getCallerIdentity":
            return {"accountId": ACCOUNT, "arn": "arn", "userId": "user", "id": ACCOUNT}, []
        if args.token.startswith("aws:cloudfront/get"):
            return {"id": f"policy-{args.args.get('name')}", "name": args.args.get("name")}, []
        return {}, []


Resources = list[tuple[str, str, dict[str, Any]]]


def build_stack(package: Path, **settings: Any) -> Resources:
    """Runs the program against the mocks and returns what it would create."""
    # Pulumi asks asyncio for the current loop; from Python 3.14 on there is none by default.
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        mocks = Mocks()
        pulumi.runtime.set_mocks(mocks, project="minus-eins", stack="test", preview=False)
        import stack

        config = stack.Settings(
            region="eu-central-1",
            model_id="eu.amazon.nova-2-lite-v1:0",
            lambda_package=str(package),
            **settings,
        )

        @pulumi.runtime.test
        def run() -> pulumi.Output[Any]:
            return pulumi.Output.all(*stack.build(config).values())

        run()
        return mocks.resources
    finally:
        asyncio.set_event_loop(None)
        loop.close()


@pytest.fixture(scope="module")
def stack_resources(tmp_path_factory) -> Resources:
    return build_stack(tmp_path_factory.mktemp("lambda"))


def of_type(resources, typ: str) -> list[tuple[str, dict[str, Any]]]:
    return [(name, inputs) for t, name, inputs in resources if t == typ]


def one(resources, typ: str, name: str) -> dict[str, Any]:
    found = [inputs for t, n, inputs in resources if t == typ and n == name]
    assert len(found) == 1, f"{typ} {name}: {len(found)}"
    return found[0]


def statements(document: str | dict) -> list[dict[str, Any]]:
    data = json.loads(document) if isinstance(document, str) else document
    return data["Statement"]


# --- Settings ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("region", "model"),
    [
        ("us-east-1", "eu.amazon.nova-2-lite-v1:0"),
        ("eu-central-1", "global.amazon.nova-2-lite-v1:0"),
    ],
)
def test_only_eu(region, model):
    import stack

    with pytest.raises(ValueError, match="EU"):
        stack.Settings(region=region, model_id=model, lambda_package=".").check()


# --- Storage -----------------------------------------------------------------------------------


def test_every_bucket_is_private_encrypted_and_tls_only(stack_resources):
    buckets = [name for name, _ in of_type(stack_resources, "aws:s3/bucket:Bucket")]
    assert sorted(buckets) == ["app", "artifacts", "documents", "photos"]
    for name in buckets:
        block = one(
            stack_resources,
            "aws:s3/bucketPublicAccessBlock:BucketPublicAccessBlock",
            f"{name}-public-access",
        )
        assert all(
            block[k]
            for k in (
                "blockPublicAcls",
                "blockPublicPolicy",
                "ignorePublicAcls",
                "restrictPublicBuckets",
            )
        )
        one(
            stack_resources,
            "aws:s3/bucketServerSideEncryptionConfiguration:BucketServerSideEncryptionConfiguration",
            f"{name}-encryption",
        )
        policy = one(stack_resources, "aws:s3/bucketPolicy:BucketPolicy", f"{name}-policy")
        deny = statements(policy["policy"])[0]
        assert deny["Effect"] == "Deny"
        assert deny["Condition"] == {"Bool": {"aws:SecureTransport": "false"}}


def test_no_bucket_with_personal_data_keeps_old_versions(stack_resources):
    """Deleted photos must be gone; only the code bucket keeps versions."""
    versioned = [
        name for name, _ in of_type(stack_resources, "aws:s3/bucketVersioning:BucketVersioning")
    ]
    assert versioned == ["artifacts-versioning"]


def test_lambdas_run_a_pinned_code_version(stack_resources):
    for name, inputs in lambdas(stack_resources).items():
        assert inputs["s3Key"] == "lambda.zip", name
        assert "s3ObjectVersion" in inputs, name


def test_photos_expire_after_a_day(stack_resources):
    rules = one(
        stack_resources,
        "aws:s3/bucketLifecycleConfiguration:BucketLifecycleConfiguration",
        "photos-lifecycle",
    )["rules"]
    assert rules[0]["expiration"]["days"] == limits.PHOTO_EXPIRATION_DAYS == 1
    assert rules[0]["filter"]["prefix"] == "uploads/"


def test_photo_upload_only_from_the_app(stack_resources):
    cors = one(
        stack_resources, "aws:s3/bucketCorsConfiguration:BucketCorsConfiguration", "photos-cors"
    )
    rule = cors["corsRules"][0]
    assert rule["allowedMethods"] == ["POST"]
    assert rule["allowedOrigins"] == ["https://d111.cloudfront.net"]


def test_jobs_expire_and_cost_nothing_when_idle(stack_resources):
    table = one(stack_resources, "aws:dynamodb/table:Table", "analyses")
    assert table["billingMode"] == "PAY_PER_REQUEST"
    assert (table["hashKey"], table["rangeKey"]) == ("owner", "id")
    assert table["ttl"] == {"attributeName": "expires_at", "enabled": True}


# --- Knowledge base ----------------------------------------------------------------------------


def test_vector_index_keeps_the_text_unfilterable(stack_resources):
    index = one(stack_resources, "aws-native:s3vectors:Index", "rules")
    assert index["metadataConfiguration"]["nonFilterableMetadataKeys"] == ["AMAZON_BEDROCK_TEXT"]
    assert index["dimension"] == 1024


def test_knowledge_base_without_chunking(stack_resources):
    source = one(stack_resources, "aws:bedrock/agentDataSource:AgentDataSource", "waste-guide")
    chunking = source["vectorIngestionConfiguration"]["chunkingConfiguration"]
    assert chunking["chunkingStrategy"] == "NONE"
    kb = one(stack_resources, "aws:bedrock/agentKnowledgeBase:AgentKnowledgeBase", "rules")
    assert kb["storageConfiguration"]["type"] == "S3_VECTORS"


# --- Lambdas -----------------------------------------------------------------------------------


def lambdas(stack_resources) -> dict[str, dict[str, Any]]:
    return {
        name: inputs for name, inputs in of_type(stack_resources, "aws:lambda/function:Function")
    }


def test_timeouts_follow_the_limits(stack_resources):
    functions = lambdas(stack_resources)
    assert functions["minus-eins-api"]["timeout"] == limits.API_LAMBDA_TIMEOUT_S
    assert functions["minus-eins-analysis"]["timeout"] == limits.ANALYSIS_LAMBDA_TIMEOUT_S


def test_analysis_runs_once_and_failures_end_the_job(stack_resources):
    config = one(
        stack_resources,
        "aws:lambda/functionEventInvokeConfig:FunctionEventInvokeConfig",
        "analysis-async",
    )
    assert config["maximumRetryAttempts"] == 0
    assert config["destinationConfig"]["onFailure"]["destination"].endswith(
        "minus-eins-analysis-failure"
    )


def test_logs_are_kept_14_days(stack_resources):
    groups = of_type(stack_resources, "aws:cloudwatch/logGroup:LogGroup")
    assert len(groups) == 4
    assert {inputs["retentionInDays"] for _, inputs in groups} == {14}


def test_analysis_gets_the_eu_model_and_the_published_guardrail_version(stack_resources):
    env = lambdas(stack_resources)["minus-eins-analysis"]["environment"]["variables"]
    assert env["MODEL_ID"].startswith("eu.")
    # The version the stack published, not the string "DRAFT" (the mocks answer "1").
    assert env["GUARDRAIL_VERSION"] == "1"


def test_no_account_number_or_mail_in_the_program():
    text = (Path(__file__).parent.parent.parent / "infra" / "stack.py").read_text(encoding="utf-8")
    import re

    assert not re.search(r"\b\d{12}\b", text)
    assert "@" not in text.replace("@dataclass", "")


# --- IAM ---------------------------------------------------------------------------------------


def role_policies(stack_resources) -> dict[str, list[dict[str, Any]]]:
    return {
        name: statements(inputs["policy"])
        for name, inputs in of_type(stack_resources, "aws:iam/rolePolicy:RolePolicy")
    }


def test_no_role_may_do_everything(stack_resources):
    for name, policy in role_policies(stack_resources).items():
        for statement in policy:
            actions = (
                statement["Action"]
                if isinstance(statement["Action"], list)
                else [statement["Action"]]
            )
            resources = (
                statement["Resource"]
                if isinstance(statement["Resource"], list)
                else [statement["Resource"]]
            )
            assert statement["Effect"] == "Allow", name
            assert not any(a == "*" or a.endswith(":*") for a in actions), (name, actions)
            assert "*" not in resources, (name, resources)


def test_api_may_write_photos_only_under_uploads(stack_resources):
    api = role_policies(stack_resources)["api-access"]
    s3 = [s for s in api if any(a.startswith("s3:") for a in s["Action"])]
    assert s3 == [
        {"Effect": "Allow", "Action": ["s3:PutObject"], "Resource": [s3[0]["Resource"][0]]}
    ]
    assert s3[0]["Resource"][0].endswith("/uploads/*")


def test_analysis_may_use_the_model_only_through_the_eu_profile(stack_resources):
    analysis = role_policies(stack_resources)["analysis-access"]
    bedrock = [s for s in analysis if "bedrock:InvokeModel" in s["Action"]]
    assert bedrock[0]["Resource"][0].endswith(":inference-profile/eu.amazon.nova-2-lite-v1:0")
    assert (
        bedrock[1]["Condition"]["StringLike"]["bedrock:InferenceProfileArn"]
        == bedrock[0]["Resource"][0]
    )
    assert not any("dynamodb:PutItem" in s["Action"] for s in analysis)


def test_brake_may_only_throttle_the_analysis(stack_resources):
    brake = role_policies(stack_resources)["brake-access"]
    assert brake[1] == {
        "Effect": "Allow",
        "Action": ["lambda:PutFunctionConcurrency"],
        "Resource": [brake[1]["Resource"][0]],
    }
    assert brake[1]["Resource"][0].endswith(":function:minus-eins-analysis")


def trust_of(stack_resources) -> dict[str, dict[str, Any]]:
    return {
        name: statements(inputs["assumeRolePolicy"])[0]
        for name, inputs in of_type(stack_resources, "aws:iam/role:Role")
    }


def test_lambda_roles_trust_only_lambda(stack_resources):
    trusts = trust_of(stack_resources)
    lambda_roles = [
        n for n, t in trusts.items() if t["Principal"]["Service"] == "lambda.amazonaws.com"
    ]
    assert len(lambda_roles) == 4
    for name in lambda_roles:
        assert trusts[name]["Action"] == "sts:AssumeRole", name


@pytest.mark.parametrize(
    ("role", "source"),
    [
        ("knowledge-base-role", f"arn:aws:bedrock:eu-central-1:{ACCOUNT}:knowledge-base/*"),
        ("budget-action-role", f"arn:aws:budgets::{ACCOUNT}:budget/minus-eins-brake"),
    ],
)
def test_service_roles_only_for_our_resources(stack_resources, role, source):
    """Confused deputy: another account's knowledge base or budget cannot use the role."""
    assert trust_of(stack_resources)[role]["Condition"] == {
        "StringEquals": {"aws:SourceAccount": ACCOUNT},
        "ArnLike": {"aws:SourceArn": source},
    }


def test_budget_role_may_attach_only_the_bedrock_deny(stack_resources):
    """Otherwise it could attach AdministratorAccess to the analysis role."""
    (statement,) = role_policies(stack_resources)["budget-action-access"]
    deny_arn = statement["Condition"]["ArnEquals"]["iam:PolicyARN"]
    assert deny_arn.endswith("/deny-bedrock")
    assert statement["Resource"][0].endswith("/analysis-role")


def test_knowledge_base_reads_only_our_documents(stack_resources):
    kb = role_policies(stack_resources)["knowledge-base-access"]
    s3 = [s for s in kb if s["Action"][0].startswith("s3:")]
    assert len(s3) == 2
    for statement in s3:
        assert statement["Condition"] == {"StringEquals": {"aws:ResourceAccount": ACCOUNT}}


# --- API, app, identity ------------------------------------------------------------------------


def test_every_route_needs_a_cognito_token(stack_resources):
    routes = of_type(stack_resources, "aws:apigatewayv2/route:Route")
    assert {inputs["routeKey"] for _, inputs in routes} == {
        "POST /api/upload-target",
        "POST /api/analysis",
        "GET /api/analysis/{id}",
        "POST /api/decision",
    }
    assert {inputs["authorizationType"] for _, inputs in routes} == {"JWT"}


def test_api_is_throttled_and_answers_within_api_gateway_limit(stack_resources):
    stage = one(stack_resources, "aws:apigatewayv2/stage:Stage", "default")
    assert stage["defaultRouteSettings"]["throttlingBurstLimit"] == 5
    integration = one(stack_resources, "aws:apigatewayv2/integration:Integration", "api-lambda")
    assert integration["payloadFormatVersion"] == "2.0"
    assert integration["timeoutMilliseconds"] < limits.API_GATEWAY_LIMIT_S * 1000


def test_no_self_sign_up(stack_resources):
    pool = one(stack_resources, "aws:cognito/userPool:UserPool", "users")
    assert pool["adminCreateUserConfig"]["allowAdminCreateUserOnly"] is True
    client = one(stack_resources, "aws:cognito/userPoolClient:UserPoolClient", "app-client")
    assert client["generateSecret"] is False


def test_security_headers(stack_resources):
    policy = one(
        stack_resources,
        "aws:cloudfront/responseHeadersPolicy:ResponseHeadersPolicy",
        "security-headers",
    )["securityHeadersConfig"]
    csp = policy["contentSecurityPolicy"]["contentSecurityPolicy"]
    assert "frame-ancestors 'none'" in csp
    assert "connect-src 'self' https://photos.s3.eu-central-1.amazonaws.com" in csp
    assert policy["frameOptions"]["frameOption"] == "DENY"
    assert policy["contentTypeOptions"]["override"] is True
    assert policy["strictTransportSecurity"]["accessControlMaxAgeSec"] >= 31_536_000


def test_app_bucket_only_for_this_distribution(stack_resources):
    policy = statements(
        one(stack_resources, "aws:s3/bucketPolicy:BucketPolicy", "app-policy")["policy"]
    )
    allow = policy[1]
    assert allow["Principal"] == {"Service": "cloudfront.amazonaws.com"}
    assert "AWS:SourceArn" in allow["Condition"]["StringEquals"]


# --- Cost brake --------------------------------------------------------------------------------


def test_brake_topic_accepts_only_budgets_and_alarms(stack_resources):
    policy = statements(
        one(stack_resources, "aws:sns/topicPolicy:TopicPolicy", "cost-brake-publishers")["policy"]
    )
    assert policy[0]["Principal"]["Service"] == [
        "budgets.amazonaws.com",
        "cloudwatch.amazonaws.com",
    ]


def test_names_the_release_command_relies_on(stack_resources):
    from minus_eins.backend import brake

    alarms = {
        i["name"] for _, i in of_type(stack_resources, "aws:cloudwatch/metricAlarm:MetricAlarm")
    }
    assert alarms == set(brake.ALARMS)
    assert (
        one(stack_resources, "aws:budgets/budget:Budget", "monthly")["name"] == brake.BRAKE_BUDGET
    )
    assert brake.ANALYSIS_FUNCTION in lambdas(stack_resources)


def run_entry_point(config: dict[str, str], package: Path) -> Resources:
    """Runs infra/__main__.py as `pulumi up` would, with this stack configuration."""
    import runpy

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        mocks = Mocks()
        pulumi.runtime.set_mocks(mocks, project="minus-eins", stack="test", preview=False)
        pulumi.runtime.set_all_config(
            {"minus-eins:lambdaPackage": str(package), **config}, secret_keys=[]
        )

        @pulumi.runtime.test
        def run() -> None:
            runpy.run_path(str(Path(__file__).parent.parent.parent / "infra" / "__main__.py"))

        run()
        return mocks.resources
    finally:
        pulumi.runtime.set_all_config({}, secret_keys=[])
        asyncio.set_event_loop(None)
        loop.close()


# How the Pulumi runtime marks a secret value on the wire.
SECRET_SIGNATURE = rpc._special_secret_sig  # noqa: SLF001 - no public name for it
BASE_CONFIG = {"aws:region": "eu-central-1", "minus-eins:modelId": "eu.amazon.nova-2-lite-v1:0"}


def test_deploy_without_alert_mail_stops(tmp_path):
    with pytest.raises(pulumi.ConfigMissingError, match="alertEmail"):
        run_entry_point(BASE_CONFIG, tmp_path)


def test_deploy_with_alert_mail_and_steps_from_the_configuration(tmp_path):
    config = {
        **BASE_CONFIG,
        "minus-eins:alertEmail": "alarm@example.org",
        "minus-eins:brakeSteps": "[100, 150]",
    }
    resources = run_entry_point(config, tmp_path)
    mail = one(resources, "aws:sns/topicSubscription:TopicSubscription", "cost-brake-mail")
    # Pulumi keeps it a secret: encrypted in the state, masked in every output.
    endpoint = mail["endpoint"]
    assert isinstance(endpoint, dict) and endpoint["value"] == "alarm@example.org"
    assert SECRET_SIGNATURE in endpoint.values()
    steps = sorted(
        a["actionThreshold"]["actionThresholdValue"]
        for _, a in of_type(resources, "aws:budgets/budgetAction:BudgetAction")
    )
    assert steps == [100, 150]


def test_alarms_and_budget_reach_the_brake(stack_resources):
    """The whole chain: alarm or budget → topic → brake Lambda. A broken link stops nothing."""
    from minus_eins.backend import telemetry

    topic_arn = one(stack_resources, "aws:sns/topic:Topic", "cost-brake")
    topic = f"arn:aws:mock:eu-central-1:{ACCOUNT}:aws:sns/topic:Topic/cost-brake"
    assert topic_arn is not None
    alarms = dict(of_type(stack_resources, "aws:cloudwatch/metricAlarm:MetricAlarm"))
    for alarm in alarms.values():
        assert alarm["alarmActions"] == [topic]
    # Same namespace, dimension and value the analysis writes (see test_worker).
    tokens = alarms["tokens-per-hour"]
    assert (tokens["namespace"], tokens["dimensions"]) == (
        telemetry.NAMESPACE,
        {"Function": telemetry.ANALYSIS},
    )
    assert alarms["analyses-per-hour"]["dimensions"] == {"FunctionName": "minus-eins-analysis"}
    budget = one(stack_resources, "aws:budgets/budget:Budget", "monthly")
    assert {t for n in budget["notifications"] for t in n["subscriberSnsTopicArns"]} == {topic}
    subscription = one(
        stack_resources, "aws:sns/topicSubscription:TopicSubscription", "cost-brake-lambda"
    )
    assert subscription["topic"] == topic
    assert subscription["endpoint"].endswith("minus-eins-brake")
    assert subscription["protocol"] == "lambda"


def test_budget_denies_bedrock_in_steps(stack_resources):
    """After a release the next step still waits: one release frees one step, not the month."""
    actions = of_type(stack_resources, "aws:budgets/budgetAction:BudgetAction")
    steps = sorted(a["actionThreshold"]["actionThresholdValue"] for _, a in actions)
    assert steps == [100, 200, 300]
    for _, action in actions:
        assert action["approvalModel"] == "AUTOMATIC"
        assert action["notificationType"] == "ACTUAL"
        assert action["definition"]["iamActionDefinition"]["policyArn"].endswith("/deny-bedrock")
    budget = one(stack_resources, "aws:budgets/budget:Budget", "monthly")
    assert sorted(n["threshold"] for n in budget["notifications"]) == [100, 200, 300]


@pytest.mark.parametrize(
    "steps", [(), (200, 100), (100, 100), (0, 100), tuple(range(100, 1200, 100))]
)
def test_brake_steps_must_make_sense(steps):
    import stack

    settings = stack.Settings(
        region="eu-central-1", model_id="eu.x", lambda_package=".", brake_steps=steps
    )
    with pytest.raises(ValueError, match="Bremsstufen"):
        settings.check()
