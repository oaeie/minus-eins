"""The CDK stack, synthesized offline: what CloudFormation would get, without AWS.

`Synthesized` turns the template into something readable: every resource under the construct
path it has in infra/parts/ (e.g. "storage/photos"), and CloudFormation functions as text:
{"Fn::GetAtt": ["storagephotos…", "Arn"]} becomes "<storage/photos.Arn>". So a test reads
`t.statements("backend/api/role/access")` and compares plain strings.
"""

import dataclasses
import importlib
import io
import json
import re
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlparse

import aws_cdk as cdk
import botocore.session
import checks
import pytest
import stack
from aws_cdk.assertions import Template

import app as entry
from minus_eins.backend import brake, limits, telemetry
from minus_eins.backend import entry as backend

ROOT = Path(__file__).parent.parent.parent
MODEL = "eu.amazon.nova-2-lite-v1:0"
PRICES = (0.3, 2.5)
CONTEXT = json.loads((ROOT / "infra" / "cdk.json").read_text(encoding="utf-8"))["context"]
# Where each Lambda lives in the construct tree.
PARTS = {
    "api": "backend/api",
    "analysis": "backend/analysis",
    "analysis-failure": "backend/analysis-failure",
    "brake": "cost-brake/brake",
}


class Synthesized:
    """The template, with every resource under the construct path we gave it."""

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

    def depends_on(self, name: str) -> set[str]:
        return {self.names[d] for d in self.by_name[name].get("DependsOn", [])}

    def text(self, value: Any) -> Any:
        """CloudFormation functions as readable text: <storage/photos.Arn>/uploads/*."""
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
        if "Fn::Select" in value:  # only for the photo bucket suffix from the stack id
            assert "AWS::StackId" in json.dumps(value), value
            return "<stack-suffix>"
        if "Fn::Sub" in value:
            return value["Fn::Sub"].replace("${AWS::AccountId}", "<account>")
        return {k: self.text(v) for k, v in value.items()}

    def statements(self, policy_name: str) -> list[dict[str, Any]]:
        return self.text(self.props(policy_name)["PolicyDocument"]["Statement"])


BASE = stack.Settings(region="eu-central-1", model_id=MODEL, lambda_package=".", prices=PRICES)


def synthesize(package: Path, **overrides: Any) -> Synthesized:
    (package / "placeholder").write_text("x")  # CDK hashes the folder as the Lambda asset
    settings = dataclasses.replace(BASE, lambda_package=str(package), **overrides)
    # The same feature flags the CLI reads from cdk.json, so tests see what deploy would.
    app = cdk.App(context=CONTEXT)
    return Synthesized(
        stack.MinusEinsStack(
            app, stack.STACK_NAME, settings=settings, env=cdk.Environment(region="eu-central-1")
        )
    )


@pytest.fixture(scope="module")
def t(tmp_path_factory) -> Synthesized:
    return synthesize(tmp_path_factory.mktemp("lambda"), alert_email="alarm@example.org")


# Every setting differs from its default, so a setting the stack ignores shows up.
CUSTOM = {
    "brake_steps": (100, 150),
    "monthly_budget_usd": 25.0,
    "hourly_cost_share": 0.1,
    "daily_cost_share": 0.4,
    "hourly_analysis_alarm": 45,
    "reserved_concurrency": 3,
    "api_burst": 7,
    "api_rate": 3.0,
    "prices": (0.4, 3.5),
    "min_score": 0.4,
}


@pytest.fixture(scope="module")
def custom(tmp_path_factory) -> Synthesized:
    return synthesize(tmp_path_factory.mktemp("lambda"), **CUSTOM)


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def functions(t: Synthesized) -> dict[str, dict[str, Any]]:
    return {f["FunctionName"]: f for f in t.of_type("AWS::Lambda::Function").values()}


def own_rights(t: Synthesized, kind: str) -> list[dict[str, Any]]:
    """The statements of a function's own policy, without its log rights."""
    policy = t.statements(f"{PARTS[kind]}/role/access")
    return [s for s in policy if s["Action"] != ["logs:CreateLogStream", "logs:PutLogEvents"]]


# --- Settings ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("region", "model"),
    [("us-east-1", MODEL), ("eu-central-1", "global.amazon.nova-2-lite-v1:0")],
)
def test_only_eu(region, model):
    with pytest.raises(ValueError, match="EU"):
        dataclasses.replace(BASE, region=region, model_id=model)


@pytest.mark.parametrize(
    "steps", [(), (200, 100), (100, 100), (0, 100), tuple(range(100, 1200, 100))]
)
def test_brake_steps_must_make_sense(steps):
    with pytest.raises(ValueError, match="Bremsstufen"):
        dataclasses.replace(BASE, brake_steps=steps)


def test_prices_must_be_real():
    with pytest.raises(ValueError, match="Preise"):
        dataclasses.replace(BASE, prices=(0.0, 2.5))


ENV = {
    "AWS_REGION": "eu-central-1",
    "MODEL_ID": MODEL,
    "ALERT_EMAIL": "alarm@example.org",
    "PRICE_INPUT": "0.3",
    "PRICE_OUTPUT": "2.5",
}


@pytest.mark.parametrize("missing", entry.REQUIRED)
def test_deploy_needs_region_model_alert_mail_and_prices(missing):
    env = {k: v for k, v in ENV.items() if k != missing}
    with pytest.raises(SystemExit, match=missing):
        entry.settings_from(env)


def test_app_passes_every_env_setting_on():
    settings = entry.settings_from(
        {
            **ENV,
            "BRAKE_STEPS": "100,150",
            "MONTHLY_BUDGET_USD": "25",
            "RESERVED_CONCURRENCY": "3",
            "MIN_SCORE": "0.4",
            "LAMBDA_PACKAGE": "/pkg",
        }
    )
    assert (settings.brake_steps, settings.prices) == ((100, 150), PRICES)
    assert (settings.monthly_budget_usd, settings.reserved_concurrency) == (25.0, 3)
    assert (settings.min_score, settings.lambda_package) == (0.4, "/pkg")


def test_unset_values_keep_the_defaults_of_settings():
    settings = entry.settings_from(ENV)
    defaults = {f.name: f.default for f in dataclasses.fields(stack.Settings)}
    for name in ("brake_steps", "monthly_budget_usd", "reserved_concurrency", "min_score"):
        assert getattr(settings, name) == defaults[name], name
    assert settings.lambda_package == str(ROOT / "build" / "lambda")


def test_no_account_number_or_mail_in_the_program():
    files = [*(ROOT / "infra").glob("*.py"), *(ROOT / "infra" / "parts").glob("*.py")]
    for file in [*files, ROOT / "infra" / "cdk.json"]:
        text = file.read_text(encoding="utf-8")
        assert not re.search(r"\b\d{12}\b", text), file.name
        assert not re.search(r"[\w.]+@[\w-]+\.\w+", text), file.name


def test_every_setting_reaches_the_template(custom):
    alarms = custom.of_type("AWS::CloudWatch::Alarm")
    assert alarms["cost-brake/cost-per-hour"]["Threshold"] == pytest.approx(25.0 * 0.1)
    assert alarms["cost-brake/cost-per-day"]["Threshold"] == pytest.approx(25.0 * 0.4)
    assert alarms["cost-brake/analyses-per-hour"]["Threshold"] == 45
    assert custom.props("cost-brake/budget")["Budget"]["BudgetLimit"] == {
        "Amount": 25.0,
        "Unit": "USD",
    }
    analysis = functions(custom)["minus-eins-analysis"]
    assert analysis["ReservedConcurrentExecutions"] == 3
    env = analysis["Environment"]["Variables"]
    assert (env["PRICE_INPUT"], env["PRICE_OUTPUT"], env["MIN_SCORE"]) == ("0.4", "3.5", "0.4")
    routes = custom.props("api/default-stage")["DefaultRouteSettings"]
    assert (routes["ThrottlingBurstLimit"], routes["ThrottlingRateLimit"]) == (7, 3.0)
    actions = custom.of_type("AWS::Budgets::BudgetsAction").values()
    assert sorted(a["ActionThreshold"]["Value"] for a in actions) == [100, 150]
    # Without ALERT_EMAIL (tests only) no mail subscription.
    assert "email" not in {s["Protocol"] for s in custom.of_type("AWS::SNS::Subscription").values()}


def test_no_reservation_unless_configured(t):
    assert "ReservedConcurrentExecutions" not in functions(t)["minus-eins-analysis"]


# --- cdk-nag -----------------------------------------------------------------------------------


def run_app(tmp_path: Path) -> None:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "placeholder").write_text("x")
    app = cdk.App(context=CONTEXT, outdir=str(tmp_path / "out"))
    entry.main({**ENV, "LAMBDA_PACKAGE": str(tmp_path / "pkg")}, app)


def test_cdk_nag_finds_nothing_we_did_not_acknowledge(tmp_path):
    run_app(tmp_path)  # raises on an open finding
    assert (tmp_path / "out" / f"{stack.STACK_NAME}.template.json").exists()


def test_an_open_finding_stops_the_synth(tmp_path, monkeypatch):
    """Counter-check: without one acknowledgment cdk-nag must fail, or it checks nothing."""
    monkeypatch.setitem(checks.ACKNOWLEDGED, "AwsSolutions-COG2", [])
    with pytest.raises(Exception, match="AwsSolutions-COG2"):
        run_app(tmp_path)


# --- Storage -----------------------------------------------------------------------------------


def test_every_bucket_is_private_encrypted_and_tls_only(t):
    buckets = t.of_type("AWS::S3::Bucket")
    assert sorted(buckets) == ["storage/app", "storage/documents", "storage/photos"]
    for name, bucket in buckets.items():
        assert set(bucket["PublicAccessBlockConfiguration"].values()) == {True}, name
        rule = bucket["BucketEncryption"]["ServerSideEncryptionConfiguration"][0]
        assert rule["ServerSideEncryptionByDefault"]["SSEAlgorithm"] == "AES256", name
        assert bucket["OwnershipControls"]["Rules"] == [{"ObjectOwnership": "BucketOwnerEnforced"}]
        assert "VersioningConfiguration" not in bucket, name  # deleted photos must be gone
        deny = [s for s in t.statements(f"{name}/Policy") if s["Effect"] == "Deny"]
        assert [s["Condition"] for s in deny] == [{"Bool": {"aws:SecureTransport": "false"}}]


def test_photos_expire_after_a_day(t):
    (rule,) = t.props("storage/photos")["LifecycleConfiguration"]["Rules"]
    assert rule["ExpirationInDays"] == limits.PHOTO_EXPIRATION_DAYS == 1
    assert rule["Prefix"] == "uploads/"


def test_photo_bucket_name_shows_no_account_number(t):
    """The app shows the upload host; the suffix comes from the stack id instead."""
    assert t.text(t.props("storage/photos")["BucketName"]) == "minus-eins-photos-<stack-suffix>"


def test_jobs_expire_and_cost_nothing_when_idle(t):
    table = t.props("storage/analyses")
    assert table["BillingMode"] == "PAY_PER_REQUEST"
    assert [k["AttributeName"] for k in table["KeySchema"]] == ["owner", "id"]
    assert table["TimeToLiveSpecification"] == {"AttributeName": "expires_at", "Enabled": True}


def test_whole_stack_can_be_deleted(t):
    """Nothing stays behind after `cdk destroy` (full buckets excepted, see private_bucket)."""
    kept = {
        n
        for n, r in t.by_name.items()
        if {r.get("DeletionPolicy"), r.get("UpdateReplacePolicy")} & {"Retain", "Snapshot"}
    }
    assert kept == set()


# --- Knowledge base and guardrail --------------------------------------------------------------


def test_vector_index_keeps_the_text_unfilterable(t):
    index = t.props("knowledge/index")
    assert index["MetadataConfiguration"]["NonFilterableMetadataKeys"] == ["AMAZON_BEDROCK_TEXT"]
    assert (index["Dimension"], index["DistanceMetric"]) == (1024, "cosine")


def test_knowledge_base_without_chunking(t):
    source = t.props("knowledge/waste-guide")
    chunking = source["VectorIngestionConfiguration"]["ChunkingConfiguration"]
    assert chunking["ChunkingStrategy"] == "NONE"
    assert source["DataDeletionPolicy"] == "RETAIN"  # deleting vectors could fail on destroy
    assert t.props("knowledge/rules")["StorageConfiguration"]["Type"] == "S3_VECTORS"


def test_knowledge_base_waits_for_its_rights(t):
    """Bedrock checks the role on creation; without the policy it may not see the index."""
    for name in ("knowledge/rules", "knowledge/waste-guide"):
        assert t.depends_on(name) >= {"knowledge/role", "knowledge/role/access"}, name


def test_guardrail_screens_prompt_attacks_on_input(t):
    config = t.props("guardrail/guardrail")["ContentPolicyConfig"]["FiltersConfig"]
    filters = {f["Type"]: f for f in config}
    assert filters.pop("PROMPT_ATTACK") == {
        "Type": "PROMPT_ATTACK",
        "InputStrength": "HIGH",
        "OutputStrength": "NONE",
    }
    assert set(filters) == {"HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT"}


def test_a_changed_guardrail_publishes_a_new_version(t, monkeypatch, tmp_path):
    """A version is only replaced when its own properties change: the description must."""
    import parts.knowledge

    before = t.props("guardrail/version")["Description"]
    original = parts.knowledge.GUARDRAIL.ContentFilterConfigProperty

    def stricter(**kwargs: Any) -> Any:
        if kwargs["type"] == "INSULTS":
            kwargs = {**kwargs, "input_strength": "HIGH"}
        return original(**kwargs)

    monkeypatch.setattr(parts.knowledge.GUARDRAIL, "ContentFilterConfigProperty", stricter)
    after = synthesize(tmp_path).props("guardrail/version")["Description"]
    assert before != after


# --- Lambdas -----------------------------------------------------------------------------------


def test_exactly_our_four_functions_and_no_hidden_helpers(t):
    """Some CDK features add their own Lambda (auto-delete, log retention): none here."""
    assert sorted(functions(t)) == sorted(f"minus-eins-{kind}" for kind in PARTS)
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


def test_functions_wait_for_their_rights(t):
    for kind, part in PARTS.items():
        assert t.depends_on(f"{part}/function") >= {f"{part}/role", f"{part}/role/access"}, kind


def test_analysis_runs_once_and_failures_end_the_job(t):
    (config,) = t.text(list(t.of_type("AWS::Lambda::EventInvokeConfig").values()))
    assert config["MaximumRetryAttempts"] == 0
    destination = config["DestinationConfig"]["OnFailure"]["Destination"]
    assert destination == "<backend/analysis-failure/function.Arn>"


def test_logs_are_kept_14_days_in_the_group_each_function_writes_to(t):
    groups = t.of_type("AWS::Logs::LogGroup")
    assert {g["RetentionInDays"] for g in groups.values()} == {14}
    for kind, part in PARTS.items():
        fn = functions(t)[f"minus-eins-{kind}"]
        assert t.text(fn["LoggingConfig"]["LogGroup"]) == f"<{part}/logs>"
        assert t.props(f"{part}/logs")["LogGroupName"] == f"/aws/lambda/minus-eins-{kind}"


def test_analysis_gets_the_eu_model_and_the_published_guardrail_version(t):
    env = t.text(functions(t)["minus-eins-analysis"]["Environment"]["Variables"])
    assert env["MODEL_ID"] == MODEL
    assert env["GUARDRAIL_VERSION"] == "<guardrail/version.Version>"  # never "DRAFT"


class ReadEnv(dict[str, str]):
    """os.environ that remembers which variables the code asked for."""

    def __init__(self, values: dict[str, str]) -> None:
        super().__init__(values)
        self.read: set[str] = set()

    def get(self, key: str, default: Any = None) -> Any:
        self.read.add(key)
        return super().get(key, default)

    def __getitem__(self, key: str) -> str:
        self.read.add(key)
        return super().__getitem__(key)


class AnyClient:
    """Stands in for every boto3 client: accepts each call, returns nothing."""

    def __getattr__(self, name: str) -> Any:
        return lambda **_: {}


@pytest.mark.parametrize("kind", list(PARTS))
def test_each_lambda_starts_with_exactly_the_variables_the_stack_sets(
    custom, tmp_path, monkeypatch, kind
):
    """Runs the real handler named in the template with the template's environment.

    A renamed, missing or unused variable, or a handler that does not exist, fails here,
    not after `cdk deploy`. AWS_REGION is set by Lambda itself.
    """
    fn = functions(custom)[f"minus-eins-{kind}"]
    points = tmp_path / "points.csv"
    points.write_text("name;route;address;opening_hours;as_of\n", encoding="utf-8")
    declared = custom.text(fn["Environment"]["Variables"])
    # References only exist after deploy: any value will do, the version must be a number.
    values = {k: "1" if str(v).startswith("<") else str(v) for k, v in declared.items()}
    if "POINTS_PATH" in values:
        values["POINTS_PATH"] = str(points)  # read at start; the real path is checked below
    env = ReadEnv({**values, "AWS_REGION": "eu-central-1"})
    monkeypatch.setattr(backend, "os", SimpleNamespace(environ=env))
    monkeypatch.setattr(backend, "_boto3_client", lambda *a, **k: AnyClient())
    monkeypatch.setattr("strands.models.BedrockModel", lambda **_: object())
    cached = (backend._api, backend._worker, backend._jobs)  # noqa: SLF001 - built once per instance
    for build in cached:
        build.cache_clear()

    module, name = fn["Handler"].rsplit(".", 1)
    handler = getattr(importlib.import_module(module), name)
    try:
        handler({}, None)  # an empty event builds everything, then does nothing
    finally:
        for build in cached:
            build.cache_clear()
    assert env.read - {"AWS_REGION"} == set(declared)


def test_data_paths_are_where_the_build_script_puts_the_files(t):
    """build-lambda.sh copies into build/lambda/data, Lambda unpacks the package to /var/task."""
    script = (ROOT / "infra" / "build-lambda.sh").read_text(encoding="utf-8")
    out = re.search(r"^out=(\S+)$", script, re.M)
    cp = re.search(r'^cp ((?:data/\S+ )+)"\$out/(\S+)/"$', script, re.M)
    assert out and cp, "build-lambda.sh changed: adjust this test"
    copied, target = cp.groups()
    assert entry.settings_from(ENV).lambda_package == str(ROOT / out.group(1))
    env = functions(t)["minus-eins-analysis"]["Environment"]["Variables"]
    for key in ("GUIDE_PATH", "POINTS_PATH"):
        path = PurePosixPath(env[key])
        assert path.parent == PurePosixPath("/var/task") / target, key
        assert f"data/{path.name}" in copied.split(), key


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


def test_each_role_has_exactly_the_rights_its_code_uses(t):
    """Least privilege both ways: a missing right breaks the app, an extra one widens it."""
    granted = {
        name: {a for s in t.statements(name) for a in as_list(s["Action"])}
        - {"logs:CreateLogStream", "logs:PutLogEvents"}
        for name in t.of_type("AWS::IAM::Policy")
    }
    reads_and_writes = {"dynamodb:GetItem", "dynamodb:UpdateItem"}
    assert granted == {
        "backend/api/role/access": reads_and_writes
        | {"dynamodb:PutItem", "s3:PutObject", "lambda:InvokeFunction"},
        "backend/analysis/role/access": reads_and_writes
        | {"s3:GetObject", "s3:DeleteObject", "bedrock:Retrieve", "bedrock:ApplyGuardrail"}
        | {"bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"},
        "backend/analysis-failure/role/access": reads_and_writes,
        "cost-brake/brake/role/access": {"lambda:PutFunctionConcurrency"},
        "knowledge/role/access": {"bedrock:InvokeModel", "s3:ListBucket", "s3:GetObject"}
        | {f"s3vectors:{a}Vectors" for a in ("Put", "Get", "Delete", "Query")}
        | {"s3vectors:GetIndex"},
        "cost-brake/action-role/access": {"iam:AttachRolePolicy", "iam:DetachRolePolicy"},
        # CDK adds this for the on-failure destination.
        "backend/analysis/role/DefaultPolicy": {"lambda:InvokeFunction"},
    }


def test_api_may_write_photos_only_under_uploads(t):
    s3 = [s for s in own_rights(t, "api") if as_list(s["Action"])[0].startswith("s3:")]
    assert [(s["Action"], s["Resource"]) for s in s3] == [
        ("s3:PutObject", "<storage/photos.Arn>/uploads/*")
    ]


def test_analysis_may_use_the_model_only_through_the_eu_profile(t):
    rights = own_rights(t, "analysis")
    invoke = [s for s in rights if "bedrock:InvokeModel" in as_list(s["Action"])]
    profile = f"arn:aws:bedrock:<region>:<account>:inference-profile/{MODEL}"
    # Either the profile itself, or the base model only when called through the profile.
    assert [s["Resource"] for s in invoke if "Condition" not in s] == [profile]
    assert [s["Condition"] for s in invoke if "Condition" in s] == [
        {"StringLike": {"bedrock:InferenceProfileArn": profile}}
    ]


def test_brake_may_only_throttle_the_analysis(t):
    assert [(s["Action"], s["Resource"]) for s in own_rights(t, "brake")] == [
        (
            "lambda:PutFunctionConcurrency",
            "arn:aws:lambda:<region>:<account>:function:minus-eins-analysis",
        )
    ]


def trust(t: Synthesized, role: str) -> dict[str, Any]:
    (statement,) = t.text(t.props(role)["AssumeRolePolicyDocument"]["Statement"])
    return statement


def test_lambda_roles_trust_only_lambda(t):
    for part in PARTS.values():
        statement = trust(t, f"{part}/role")
        assert statement["Principal"] == {"Service": "lambda.amazonaws.com"}
        assert statement["Action"] == "sts:AssumeRole"
        assert "Condition" not in statement  # the Lambda docs show none


@pytest.mark.parametrize(
    ("role", "source"),
    [
        ("knowledge/role", "arn:aws:bedrock:<region>:<account>:knowledge-base/*"),
        # Budgets requires exactly this form (Cost Management docs, confused deputy).
        ("cost-brake/action-role", "arn:aws:budgets::<account>:budget/*"),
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
    (statement,) = t.statements("cost-brake/action-role/access")
    assert statement["Resource"] == "<backend/analysis/role.Arn>"
    assert statement["Condition"] == {"ArnEquals": {"iam:PolicyARN": "<cost-brake/deny-bedrock>"}}


def test_the_budget_denies_all_of_bedrock_to_the_analysis_only(t):
    (name,) = t.of_type("AWS::IAM::ManagedPolicy")
    (deny,) = t.statements(name)
    assert (deny["Effect"], deny["Action"], deny["Resource"]) == ("Deny", "bedrock:*", "*")
    for action in t.text(t.of_type("AWS::Budgets::BudgetsAction")).values():
        assert action["Definition"]["IamActionDefinition"]["Roles"] == ["<backend/analysis/role>"]


def test_knowledge_base_reads_only_our_documents(t):
    statements = t.statements("knowledge/role/access")
    s3 = [s for s in statements if as_list(s["Action"])[0].startswith("s3:")]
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


def test_only_tokens_of_our_app_client_and_srp_login(t):
    client = t.props("api/users/app-client")
    assert client["ExplicitAuthFlows"] == ["ALLOW_USER_SRP_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
    assert client["GenerateSecret"] is False
    assert "AllowedOAuthFlows" not in client  # no hosted UI: no implicit flow, no callback
    (authorizer,) = t.text(list(t.of_type("AWS::ApiGatewayV2::Authorizer").values()))
    assert authorizer["JwtConfiguration"]["Audience"] == ["<api/users/app-client>"]
    assert authorizer["JwtConfiguration"]["Issuer"].endswith("/<api/users>")
    pool = t.props("api/users")
    assert pool["AdminCreateUserConfig"]["AllowAdminCreateUserOnly"] is True  # no sign-up
    assert pool["Policies"]["PasswordPolicy"]["MinimumLength"] >= 14


def test_api_is_throttled_and_answers_within_api_gateway_limit(t):
    stage = t.props("api/default-stage")
    assert stage["StageName"] == "$default"
    assert stage["DefaultRouteSettings"]["ThrottlingBurstLimit"] == BASE.api_burst
    (integration,) = t.of_type("AWS::ApiGatewayV2::Integration").values()
    assert integration["PayloadFormatVersion"] == "2.0"
    assert integration["TimeoutInMillis"] < limits.API_GATEWAY_LIMIT_S * 1000


def csp_of(t: Synthesized) -> str:
    config = t.text(t.props("delivery/security-headers")["ResponseHeadersPolicyConfig"])
    return config["SecurityHeadersConfig"]["ContentSecurityPolicy"]["ContentSecurityPolicy"]


def test_security_headers(t):
    config = t.text(t.props("delivery/security-headers")["ResponseHeadersPolicyConfig"])
    headers = config["SecurityHeadersConfig"]
    assert "frame-ancestors 'none'" in csp_of(t)
    assert headers["FrameOptions"]["FrameOption"] == "DENY"
    assert headers["ContentTypeOptions"]["Override"] is True
    assert headers["StrictTransportSecurity"]["AccessControlMaxAgeSec"] >= 31_536_000


def test_browser_may_reach_only_us_the_photo_bucket_and_cognito(t):
    (connect,) = [d for d in csp_of(t).split("; ") if d.startswith("connect-src ")]
    assert connect.split()[1:] == [
        "'self'",
        "https://minus-eins-photos-<stack-suffix>.s3.<region>.amazonaws.com",
        "https://cognito-idp.<region>.amazonaws.com",  # the login (SRP) talks to Cognito
    ]


def test_presigned_post_goes_to_the_host_that_csp_and_cors_allow(t):
    """The app posts the photo straight to post["url"]: CSP connect-src must name that host."""
    region = "eu-central-1"
    rendered = {"<stack-suffix>": "abc", "<region>": region}

    def real(text: str) -> str:
        for token, value in rendered.items():
            text = text.replace(token, value)
        return text

    bucket = real(t.text(t.props("storage/photos")["BucketName"]))
    session = botocore.session.get_session()

    def client(service: str, **kwargs: Any) -> Any:  # like boto3.client, signs offline
        return session.create_client(
            service, aws_access_key_id="x", aws_secret_access_key="y", **kwargs
        )

    env = {"AWS_REGION": region, "TABLE_NAME": "t", "ANALYSIS_FUNCTION": "f"}
    api = backend.build_api({**env, "PHOTO_BUCKET": bucket}, client)
    url = urlparse(api.photos.upload_target("owner").url)
    (connect,) = [d for d in csp_of(t).split("; ") if d.startswith("connect-src ")]
    assert f"{url.scheme}://{url.netloc}" in real(connect).split()[1:]
    (cors,) = t.props("storage/photos")["CorsConfiguration"]["CorsRules"]
    assert cors["AllowedMethods"] == ["POST"]
    assert t.text(cors["AllowedOrigins"]) == ["https://<delivery/distribution.DomainName>"]


CACHING_DISABLED = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"  # AWS managed cache policy


def test_cloudfront_only_https_cheapest_edges_and_api_never_cached(t):
    config = t.props("delivery/distribution")["DistributionConfig"]
    behaviors = [config["DefaultCacheBehavior"], *config["CacheBehaviors"]]
    assert {b["ViewerProtocolPolicy"] for b in behaviors} <= {"redirect-to-https", "https-only"}
    (api,) = [b for b in config["CacheBehaviors"] if b["PathPattern"] == "/api/*"]
    assert api["CachePolicyId"] == CACHING_DISABLED
    assert config["PriceClass"] == "PriceClass_100"


def test_app_bucket_only_for_this_distribution(t):
    (allow,) = [s for s in t.statements("storage/app/Policy") if s["Effect"] == "Allow"]
    assert allow["Principal"] == {"Service": "cloudfront.amazonaws.com"}
    source = allow["Condition"]["StringEquals"]["AWS:SourceArn"]
    assert source.endswith("<delivery/distribution>")


# --- Cost brake --------------------------------------------------------------------------------


def test_brake_topic_accepts_only_our_budget_and_our_alarms_over_tls(t):
    statements = {s.get("Sid"): s for s in t.statements("cost-brake/topic/Policy")}
    assert statements.pop("BudgetsOnly")["Condition"] == {
        "StringEquals": {"aws:SourceAccount": "<account>"},
        "ArnLike": {"aws:SourceArn": "arn:aws:budgets::<account>:*"},
    }
    alarms = statements.pop("OurAlarmsOnly")
    assert alarms["Principal"] == {"Service": "cloudwatch.amazonaws.com"}
    assert alarms["Condition"]["ArnLike"] == {
        "aws:SourceArn": "arn:aws:cloudwatch:<region>:<account>:alarm:minus-eins-*"
    }
    # What is left is CDK's enforce_ssl: deny without TLS.
    (tls,) = statements.values()
    assert (tls["Effect"], tls["Condition"]) == ("Deny", {"Bool": {"aws:SecureTransport": "false"}})


def test_names_the_release_command_relies_on(t):
    alarms = {a["AlarmName"] for a in t.of_type("AWS::CloudWatch::Alarm").values()}
    assert alarms == set(brake.ALARMS)
    assert t.props("cost-brake/budget")["Budget"]["BudgetName"] == brake.BRAKE_BUDGET
    assert brake.ANALYSIS_FUNCTION in functions(t)


def test_alarms_and_budget_reach_the_brake(t):
    """The whole chain: alarm or budget → topic → brake Lambda. A broken link stops nothing."""
    for alarm in t.text(t.of_type("AWS::CloudWatch::Alarm")).values():
        assert alarm["AlarmActions"] == ["<cost-brake/topic>"]
    notifications = t.text(t.props("cost-brake/budget")["NotificationsWithSubscribers"])
    assert {s["Address"] for n in notifications for s in n["Subscribers"]} == {"<cost-brake/topic>"}
    subscriptions = {
        s["Protocol"]: s for s in t.text(list(t.of_type("AWS::SNS::Subscription").values()))
    }
    assert subscriptions["lambda"]["TopicArn"] == "<cost-brake/topic>"
    assert subscriptions["lambda"]["Endpoint"] == "<cost-brake/brake/function.Arn>"
    assert subscriptions["email"]["Endpoint"] == "alarm@example.org"


def test_cost_alarms_count_what_the_analysis_really_emits(t):
    """Same namespace, metric and dimension the analysis writes (telemetry.py)."""
    line = telemetry.analysis_finished(
        function=telemetry.ANALYSIS, outcome="done", milliseconds=1, cost_usd=0.1, out=io.StringIO()
    )
    (emitted,) = line["_aws"]["CloudWatchMetrics"]  # type: ignore[index]
    assert "CostUsd" in {m["Name"] for m in emitted["Metrics"]}
    assert ["Function"] in emitted["Dimensions"]
    alarms = t.of_type("AWS::CloudWatch::Alarm")
    for name, period in (("cost-per-hour", 3600), ("cost-per-day", 86400)):
        alarm = alarms[f"cost-brake/{name}"]
        assert (alarm["Namespace"], alarm["MetricName"]) == (telemetry.NAMESPACE, "CostUsd")
        assert alarm["Dimensions"] == [{"Name": "Function", "Value": telemetry.ANALYSIS}]
        assert (alarm["Period"], alarm["Statistic"]) == (period, "Sum")
    assert alarms["cost-brake/cost-per-hour"]["Threshold"] == pytest.approx(10.0 * 0.05)
    for alarm in alarms.values():
        assert alarm["EvaluationPeriods"] == 1
        assert alarm["TreatMissingData"] == "notBreaching"  # no use, no alarm


def test_analyses_and_brake_errors_are_watched(t):
    alarms = t.text(t.of_type("AWS::CloudWatch::Alarm"))
    analyses = alarms["cost-brake/analyses-per-hour"]
    assert (analyses["Namespace"], analyses["MetricName"]) == ("AWS/Lambda", "Invocations")
    assert analyses["Dimensions"] == [
        {"Name": "FunctionName", "Value": "<backend/analysis/function>"}
    ]
    errors = alarms["cost-brake/brake-errors"]
    assert (errors["MetricName"], errors["Threshold"]) == ("Errors", 0)
    assert errors["Dimensions"] == [
        {"Name": "FunctionName", "Value": "<cost-brake/brake/function>"}
    ]


def test_budget_denies_bedrock_in_steps(t):
    """After a release the next step still waits: one release frees one step, not the month."""
    actions = t.text(t.of_type("AWS::Budgets::BudgetsAction"))
    assert sorted(a["ActionThreshold"]["Value"] for a in actions.values()) == [100, 200, 300]
    for action in actions.values():
        assert (action["ApprovalModel"], action["NotificationType"]) == ("AUTOMATIC", "ACTUAL")
        assert (
            action["Definition"]["IamActionDefinition"]["PolicyArn"] == "<cost-brake/deny-bedrock>"
        )
        assert action["BudgetName"] == brake.BRAKE_BUDGET
    notifications = t.props("cost-brake/budget")["NotificationsWithSubscribers"]
    for n in notifications:
        assert (n["Notification"]["NotificationType"], n["Notification"]["ThresholdType"]) == (
            "ACTUAL",
            "PERCENTAGE",
        )
    assert sorted(n["Notification"]["Threshold"] for n in notifications) == [100, 200, 300]


def test_budget_parts_wait_for_what_they_check(t):
    """Budgets checks topic access and the action role on creation."""
    assert t.depends_on("cost-brake/budget") >= {"cost-brake/topic", "cost-brake/topic/Policy"}
    for step in (100, 200, 300):
        assert t.depends_on(f"cost-brake/deny-bedrock-at-{step}") >= {
            "cost-brake/budget",
            "cost-brake/action-role",
            "cost-brake/action-role/access",
        }
