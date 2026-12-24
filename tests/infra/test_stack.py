"""The CDK stack, synthesized offline: what CloudFormation would get, without AWS."""

import json
import re
import sys
from pathlib import Path
from typing import Any

import aws_cdk as cdk
import pytest
from aws_cdk.assertions import Template

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "infra"))

import stack  # noqa: E402

import app as entry  # noqa: E402 - after the path is set
from minus_eins.backend import brake, limits, telemetry  # noqa: E402

ROOT = Path(__file__).parent.parent.parent
MODEL = "eu.amazon.nova-2-lite-v1:0"


class Synthesized:
    """The template, with every resource under the name we gave it in stack.py."""

    def __init__(self, s: cdk.Stack) -> None:
        template = Template.from_stack(s).to_json()
        self.raw = template["Resources"]
        self.names: dict[str, str] = {}
        for construct in s.node.find_all():
            if isinstance(construct, cdk.CfnElement):
                path = construct.node.path.removeprefix(f"{s.stack_name}/")
                self.names[s.resolve(construct.logical_id)] = path.removesuffix("/Resource")
        self.by_name = {self.names[k]: v for k, v in self.raw.items()}

    def of_type(self, typ: str) -> dict[str, dict[str, Any]]:
        return {n: r["Properties"] for n, r in self.by_name.items() if r["Type"] == typ}

    def props(self, name: str) -> dict[str, Any]:
        return self.by_name[name]["Properties"]

    def text(self, value: Any) -> Any:
        """CloudFormation functions as readable text: <photos.Arn>/uploads/*, <account>."""
        if isinstance(value, list):
            return [self.text(v) for v in value]
        if not isinstance(value, dict):
            return value
        if "Ref" in value:
            ref = value["Ref"]
            pseudo = {"AWS::AccountId": "<account>", "AWS::Region": "<region>"}
            return pseudo.get(ref) or f"<{self.names.get(ref, ref)}>"
        if "Fn::GetAtt" in value:
            ref, attr = value["Fn::GetAtt"]
            return f"<{self.names.get(ref, ref)}.{attr}>"
        if "Fn::Join" in value:
            sep, parts = value["Fn::Join"]
            return sep.join(str(self.text(p)) for p in parts)
        if "Fn::Sub" in value:
            return value["Fn::Sub"].replace("${AWS::AccountId}", "<account>")
        return {k: self.text(v) for k, v in value.items()}

    def statements(self, policy_name: str) -> list[dict[str, Any]]:
        return self.text(self.props(policy_name)["PolicyDocument"]["Statement"])


def synthesize(package: Path, **settings: Any) -> Synthesized:
    (package / "placeholder").write_text("x")  # CDK hashes the folder as the Lambda asset
    config = stack.Settings(region="eu-central-1", model_id=MODEL, lambda_package=str(package))
    for key, value in settings.items():
        setattr(config, key, value)
    # The same feature flags the CLI reads from cdk.json, so tests see what deploy would.
    context = json.loads((ROOT / "infra" / "cdk.json").read_text(encoding="utf-8"))["context"]
    app = cdk.App(context=context)
    return Synthesized(
        stack.MinusEinsStack(app, config, env=cdk.Environment(region="eu-central-1"))
    )


@pytest.fixture(scope="module")
def t(tmp_path_factory) -> Synthesized:
    return synthesize(tmp_path_factory.mktemp("lambda"), alert_email="alarm@example.org")


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


# --- Settings ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("region", "model"),
    [("us-east-1", MODEL), ("eu-central-1", "global.amazon.nova-2-lite-v1:0")],
)
def test_only_eu(region, model):
    with pytest.raises(ValueError, match="EU"):
        stack.Settings(region=region, model_id=model, lambda_package=".").check()


@pytest.mark.parametrize(
    "steps", [(), (200, 100), (100, 100), (0, 100), tuple(range(100, 1200, 100))]
)
def test_brake_steps_must_make_sense(steps):
    settings = stack.Settings(
        region="eu-central-1", model_id="eu.x", lambda_package=".", brake_steps=steps
    )
    with pytest.raises(ValueError, match="Bremsstufen"):
        settings.check()


ENV = {"AWS_REGION": "eu-central-1", "MODEL_ID": MODEL, "ALERT_EMAIL": "alarm@example.org"}


@pytest.mark.parametrize("missing", ["AWS_REGION", "MODEL_ID", "ALERT_EMAIL"])
def test_deploy_needs_region_model_and_alert_mail(missing):
    env = {k: v for k, v in ENV.items() if k != missing}
    with pytest.raises(SystemExit, match=missing):
        entry.settings_from(env)


def test_settings_from_env():
    settings = entry.settings_from(
        {**ENV, "BRAKE_STEPS": "100,150", "PRICE_INPUT": "0.3", "PRICE_OUTPUT": "2.5"}
    )
    assert settings.brake_steps == (100, 150)
    assert settings.prices == (0.3, 2.5)
    assert settings.reserved_concurrency is None
    assert settings.lambda_package == str(ROOT / "build" / "lambda")


def test_no_account_number_or_mail_in_the_program():
    for name in ("stack.py", "app.py", "cdk.json"):
        text = (ROOT / "infra" / name).read_text(encoding="utf-8")
        assert not re.search(r"\b\d{12}\b", text), name
        assert not re.search(r"[\w.]+@[\w-]+\.\w+", text), name


# --- Storage -----------------------------------------------------------------------------------


def test_every_bucket_is_private_encrypted_and_tls_only(t):
    buckets = t.of_type("AWS::S3::Bucket")
    assert sorted(buckets) == ["app", "documents", "photos"]
    for name, bucket in buckets.items():
        assert set(bucket["PublicAccessBlockConfiguration"].values()) == {True}, name
        rule = bucket["BucketEncryption"]["ServerSideEncryptionConfiguration"][0]
        assert rule["ServerSideEncryptionByDefault"]["SSEAlgorithm"] == "AES256", name
        assert bucket["OwnershipControls"]["Rules"] == [{"ObjectOwnership": "BucketOwnerEnforced"}]
        deny = t.statements(f"{name}/Policy")[0]
        assert deny["Effect"] == "Deny"
        assert deny["Condition"] == {"Bool": {"aws:SecureTransport": "false"}}


def test_no_bucket_keeps_old_versions(t):
    """Deleted photos must be gone."""
    for name, bucket in t.of_type("AWS::S3::Bucket").items():
        assert "VersioningConfiguration" not in bucket, name


def test_photos_expire_after_a_day(t):
    (rule,) = t.props("photos")["LifecycleConfiguration"]["Rules"]
    assert rule["ExpirationInDays"] == limits.PHOTO_EXPIRATION_DAYS == 1
    assert rule["Prefix"] == "uploads/"


def test_photo_upload_only_from_the_app(t):
    (rule,) = t.text(t.props("photos")["CorsConfiguration"]["CorsRules"])
    assert rule["AllowedMethods"] == ["POST"]
    assert rule["AllowedOrigins"] == ["https://<app-distribution.DomainName>"]


def test_jobs_expire_and_cost_nothing_when_idle(t):
    table = t.props("analyses")
    assert table["BillingMode"] == "PAY_PER_REQUEST"
    assert [k["AttributeName"] for k in table["KeySchema"]] == ["owner", "id"]
    assert table["TimeToLiveSpecification"] == {"AttributeName": "expires_at", "Enabled": True}


# --- Knowledge base ----------------------------------------------------------------------------


def test_vector_index_keeps_the_text_unfilterable(t):
    index = t.props("rules-index")
    assert index["MetadataConfiguration"]["NonFilterableMetadataKeys"] == ["AMAZON_BEDROCK_TEXT"]
    assert (index["Dimension"], index["DistanceMetric"]) == (1024, "cosine")


def test_knowledge_base_without_chunking(t):
    source = t.props("waste-guide")
    chunking = source["VectorIngestionConfiguration"]["ChunkingConfiguration"]
    assert chunking["ChunkingStrategy"] == "NONE"
    assert t.props("rules")["StorageConfiguration"]["Type"] == "S3_VECTORS"


# --- Lambdas -----------------------------------------------------------------------------------


def functions(t: Synthesized) -> dict[str, dict[str, Any]]:
    return {f["FunctionName"]: f for f in t.of_type("AWS::Lambda::Function").values()}


def test_exactly_our_four_functions_and_no_hidden_helpers(t):
    """Some CDK features add their own Lambda (auto-delete, log retention): none here."""
    assert sorted(functions(t)) == sorted(
        f"minus-eins-{k}" for k in ("api", "analysis", "analysis-failure", "brake")
    )
    assert not [n for n, r in t.by_name.items() if r["Type"].startswith("Custom::")]


def test_functions_run_python_3_14_on_arm_with_one_content_addressed_package(t):
    fns = functions(t).values()
    assert {(f["Runtime"], tuple(f["Architectures"])) for f in fns} == {("python3.14", ("arm64",))}
    keys = {f["Code"]["S3Key"] for f in fns}
    assert len(keys) == 1 and re.fullmatch(r"[0-9a-f]{64}\.zip", keys.pop())


def test_timeouts_follow_the_limits(t):
    fns = functions(t)
    assert fns["minus-eins-api"]["Timeout"] == limits.API_LAMBDA_TIMEOUT_S
    assert fns["minus-eins-analysis"]["Timeout"] == limits.ANALYSIS_LAMBDA_TIMEOUT_S


def test_analysis_runs_once_and_failures_end_the_job(t):
    (config,) = t.text(list(t.of_type("AWS::Lambda::EventInvokeConfig").values()))
    assert config["MaximumRetryAttempts"] == 0
    assert (
        config["DestinationConfig"]["OnFailure"]["Destination"] == "<analysis-failure-function.Arn>"
    )


def test_logs_are_kept_14_days_in_the_group_each_function_writes_to(t):
    groups = t.of_type("AWS::Logs::LogGroup")
    assert {g["RetentionInDays"] for g in groups.values()} == {14}
    for name, fn in functions(t).items():
        assert fn["LoggingConfig"]["LogGroup"] == {
            "Ref": next(
                k for k, v in t.names.items() if v == f"{name.removeprefix('minus-eins-')}-logs"
            )
        }


def test_analysis_gets_the_eu_model_and_the_published_guardrail_version(t):
    env = t.text(functions(t)["minus-eins-analysis"]["Environment"]["Variables"])
    assert env["MODEL_ID"] == MODEL
    assert env["GUARDRAIL_VERSION"] == "<guardrail-version.Version>"  # never "DRAFT"


# --- IAM ---------------------------------------------------------------------------------------


def test_no_role_may_do_everything(t):
    for name in t.of_type("AWS::IAM::Policy"):
        for statement in t.statements(name):
            assert statement["Effect"] == "Allow", name
            actions = as_list(statement["Action"])
            assert not any(a == "*" or a.endswith(":*") for a in actions), (name, actions)
            assert "*" not in as_list(statement["Resource"]), name
    for name, role in t.of_type("AWS::IAM::Role").items():
        assert "ManagedPolicyArns" not in role, name  # e.g. CDK's default logs:* on everything


def test_the_only_managed_policy_is_the_bedrock_deny(t):
    (name,) = t.of_type("AWS::IAM::ManagedPolicy")
    assert [s["Effect"] for s in t.statements(name)] == ["Deny"]


def test_api_may_write_photos_only_under_uploads(t):
    s3 = [s for s in t.statements("api-access") if as_list(s["Action"])[0].startswith("s3:")]
    assert [(s["Action"], s["Resource"]) for s in s3] == [
        ("s3:PutObject", "<photos.Arn>/uploads/*")
    ]


def test_analysis_may_use_the_model_only_through_the_eu_profile(t):
    statements = t.statements("analysis-access")
    invoke = [s for s in statements if "bedrock:InvokeModel" in as_list(s["Action"])]
    profile = f"arn:aws:bedrock:<region>:<account>:inference-profile/{MODEL}"
    assert invoke[0]["Resource"] == profile
    assert invoke[1]["Condition"] == {"StringLike": {"bedrock:InferenceProfileArn": profile}}
    assert not any("dynamodb:PutItem" in as_list(s["Action"]) for s in statements)


def test_brake_may_only_throttle_the_analysis(t):
    _, rule = t.statements("brake-access")
    assert (rule["Action"], rule["Resource"]) == (
        "lambda:PutFunctionConcurrency",
        "arn:aws:lambda:<region>:<account>:function:minus-eins-analysis",
    )


def trust(t: Synthesized, role: str) -> dict[str, Any]:
    (statement,) = t.text(t.props(role)["AssumeRolePolicyDocument"]["Statement"])
    return statement


def test_lambda_roles_trust_only_lambda(t):
    for kind in ("api", "analysis", "analysis-failure", "brake"):
        statement = trust(t, f"{kind}-role")
        assert statement["Principal"] == {"Service": "lambda.amazonaws.com"}
        assert statement["Action"] == "sts:AssumeRole"


@pytest.mark.parametrize(
    ("role", "source"),
    [
        ("knowledge-base-role", "arn:aws:bedrock:<region>:<account>:knowledge-base/*"),
        ("budget-action-role", "arn:aws:budgets::<account>:budget/minus-eins-brake"),
    ],
)
def test_service_roles_only_for_our_resources(t, role, source):
    """Confused deputy: another account's knowledge base or budget cannot use the role."""
    assert trust(t, role)["Condition"] == {
        "StringEquals": {"aws:SourceAccount": "<account>"},
        "ArnLike": {"aws:SourceArn": source},
    }


def test_budget_role_may_attach_only_the_bedrock_deny(t):
    """Otherwise it could attach AdministratorAccess to the analysis role."""
    (statement,) = t.statements("budget-action-access")
    assert statement["Resource"] == "<analysis-role.Arn>"
    assert statement["Condition"] == {"ArnEquals": {"iam:PolicyARN": "<deny-bedrock>"}}


def test_knowledge_base_reads_only_our_documents(t):
    s3 = [
        s
        for s in t.statements("knowledge-base-access")
        if as_list(s["Action"])[0].startswith("s3:")
    ]
    assert len(s3) == 2
    for statement in s3:
        assert statement["Condition"] == {"StringEquals": {"aws:ResourceAccount": "<account>"}}


# --- API, app, identity ------------------------------------------------------------------------


def test_every_route_needs_a_cognito_token(t):
    routes = t.of_type("AWS::ApiGatewayV2::Route").values()
    assert {r["RouteKey"] for r in routes} == {
        "POST /api/upload-target",
        "POST /api/analysis",
        "GET /api/analysis/{id}",
        "POST /api/decision",
    }
    assert {r["AuthorizationType"] for r in routes} == {"JWT"}


def test_api_is_throttled_and_answers_within_api_gateway_limit(t):
    stage = t.props("default-stage")
    assert stage["StageName"] == "$default"
    assert stage["DefaultRouteSettings"]["ThrottlingBurstLimit"] == 5
    (integration,) = t.of_type("AWS::ApiGatewayV2::Integration").values()
    assert integration["PayloadFormatVersion"] == "2.0"
    assert integration["TimeoutInMillis"] < limits.API_GATEWAY_LIMIT_S * 1000


def test_no_self_sign_up(t):
    assert t.props("users")["AdminCreateUserConfig"]["AllowAdminCreateUserOnly"] is True
    assert t.props("users/app-client")["GenerateSecret"] is False


def test_security_headers(t):
    config = t.text(t.props("security-headers")["ResponseHeadersPolicyConfig"])
    headers = config["SecurityHeadersConfig"]
    csp = headers["ContentSecurityPolicy"]["ContentSecurityPolicy"]
    assert "frame-ancestors 'none'" in csp
    photos = "https://minus-eins-photos-<account>-<region>.s3.<region>.amazonaws.com"
    assert f"connect-src 'self' {photos}" in csp
    assert headers["FrameOptions"]["FrameOption"] == "DENY"
    assert headers["ContentTypeOptions"]["Override"] is True
    assert headers["StrictTransportSecurity"]["AccessControlMaxAgeSec"] >= 31_536_000


def test_csp_names_the_real_photo_bucket(t):
    assert t.text(t.props("photos")["BucketName"]) == "minus-eins-photos-<account>-<region>"


def test_app_bucket_only_for_this_distribution(t):
    allow = t.statements("app/Policy")[1]
    assert allow["Principal"] == {"Service": "cloudfront.amazonaws.com"}
    assert allow["Condition"]["StringEquals"]["AWS:SourceArn"].endswith("<app-distribution>")


# --- Cost brake --------------------------------------------------------------------------------


def test_brake_topic_accepts_only_budgets_and_alarms(t):
    (statement,) = t.statements("cost-brake/Policy")
    assert sorted(statement["Principal"]["Service"]) == [
        "budgets.amazonaws.com",
        "cloudwatch.amazonaws.com",
    ]
    assert statement["Condition"] == {"StringEquals": {"aws:SourceAccount": "<account>"}}


def test_names_the_release_command_relies_on(t):
    alarms = {a["AlarmName"] for a in t.of_type("AWS::CloudWatch::Alarm").values()}
    assert alarms == set(brake.ALARMS)
    assert t.props("monthly")["Budget"]["BudgetName"] == brake.BRAKE_BUDGET
    assert brake.ANALYSIS_FUNCTION in functions(t)


def test_alarms_and_budget_reach_the_brake(t):
    """The whole chain: alarm or budget → topic → brake Lambda. A broken link stops nothing."""
    alarms = t.text(t.of_type("AWS::CloudWatch::Alarm"))
    for alarm in alarms.values():
        assert alarm["AlarmActions"] == ["<cost-brake>"]
    # Same namespace, dimension and value the analysis writes (see test_worker).
    tokens = alarms["tokens-per-hour"]
    assert (tokens["Namespace"], tokens["Dimensions"]) == (
        telemetry.NAMESPACE,
        [{"Name": "Function", "Value": telemetry.ANALYSIS}],
    )
    assert alarms["analyses-per-hour"]["Dimensions"] == [
        {"Name": "FunctionName", "Value": "<analysis-function>"}
    ]
    notifications = t.text(t.props("monthly")["NotificationsWithSubscribers"])
    assert {s["Address"] for n in notifications for s in n["Subscribers"]} == {"<cost-brake>"}
    subscriptions = {
        s["Protocol"]: s for s in t.text(list(t.of_type("AWS::SNS::Subscription").values()))
    }
    assert subscriptions["lambda"]["TopicArn"] == "<cost-brake>"
    assert subscriptions["lambda"]["Endpoint"] == "<brake-function.Arn>"
    assert subscriptions["email"]["Endpoint"] == "alarm@example.org"


def test_budget_denies_bedrock_in_steps(t):
    """After a release the next step still waits: one release frees one step, not the month."""
    actions = t.text(t.of_type("AWS::Budgets::BudgetsAction"))
    assert sorted(a["ActionThreshold"]["Value"] for a in actions.values()) == [100, 200, 300]
    for action in actions.values():
        assert (action["ApprovalModel"], action["NotificationType"]) == ("AUTOMATIC", "ACTUAL")
        assert action["Definition"]["IamActionDefinition"]["PolicyArn"] == "<deny-bedrock>"
        assert action["BudgetName"] == brake.BRAKE_BUDGET
    notifications = t.props("monthly")["NotificationsWithSubscribers"]
    assert sorted(n["Notification"]["Threshold"] for n in notifications) == [100, 200, 300]


def test_steps_from_the_settings_reach_the_budget(tmp_path):
    t = synthesize(tmp_path, brake_steps=(100, 150))
    actions = t.of_type("AWS::Budgets::BudgetsAction").values()
    assert sorted(a["ActionThreshold"]["Value"] for a in actions) == [100, 150]
    assert "email" not in {s["Protocol"] for s in t.of_type("AWS::SNS::Subscription").values()}


def test_template_is_plain_json(t):
    """What `cdk synth` writes must serialize; a stray Python object would break the deploy."""
    json.dumps(t.raw)
