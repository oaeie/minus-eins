"""Small helpers every part uses: IAM statements, private buckets, roles, Lambda functions.

About `# pyright: ignore[reportArgumentType]` in infra/: jsii describes CDK interfaces
(IPrincipal, IFunction …) as Protocols whose parameter names differ from the classes
(`_scope` vs `scope`), so pyright rejects valid calls. Only those lines are marked; pyright
reports a mark that is no longer needed (reportUnnecessaryTypeIgnoreComment).
"""

from typing import Any

import aws_cdk as cdk
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk import aws_s3 as s3
from constructs import Construct

RUNTIME = lambda_.Runtime.PYTHON_3_14
ARCHITECTURE = lambda_.Architecture.ARM_64  # Graviton: cheaper per millisecond than x86
LOG_RETENTION = logs.RetentionDays.TWO_WEEKS
LOGS_WRITE = ["logs:CreateLogStream", "logs:PutLogEvents"]


def allow(actions: list[str], resources: list[str], **condition: Any) -> iam.PolicyStatement:
    """`allow(["s3:GetObject"], [arn], StringEquals={...})`: one Allow statement."""
    return iam.PolicyStatement(actions=actions, resources=resources, conditions=condition or None)


def private_bucket(
    scope: Construct,
    name: str,
    *,
    bucket_name: str | None = None,
    lifecycle: list[s3.LifecycleRule] | None = None,
) -> s3.Bucket:
    """No public access, SSE-S3, TLS only, no versioning (deleted photos must be gone)."""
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
        # No auto_delete_objects: its helper Lambda would need wide S3 rights.
        removal_policy=cdk.RemovalPolicy.DESTROY,
    )


def service_role(scope: Construct, name: str, service: str, source_arn: str) -> iam.Role:
    """Only this service, only for this account and these resources (confused deputy)."""
    return iam.Role(
        scope,
        name,
        assumed_by=iam.ServicePrincipal(  # pyright: ignore[reportArgumentType]
            service,
            conditions={
                "StringEquals": {"aws:SourceAccount": cdk.Aws.ACCOUNT_ID},
                "ArnLike": {"aws:SourceArn": source_arn},
            },
        ),
    )


def function_arn(name: str) -> str:
    """ARN from the fixed name: usable before the function exists, so no cycles."""
    return f"arn:aws:lambda:{cdk.Aws.REGION}:{cdk.Aws.ACCOUNT_ID}:function:{name}"


class Function(Construct):
    """A Lambda with its own role, its own log group and exactly the rights given.

    The role trusts only Lambda and has no managed policy: CDK's default
    (AWSLambdaBasicExecutionRole) would allow logs on every log group.
    """

    def __init__(
        self,
        scope: Construct,
        kind: str,
        *,
        code: lambda_.Code,
        handler: str,
        timeout_s: int,
        memory_mb: int,
        environment: dict[str, str],
        rights: list[iam.PolicyStatement],
        reserved: int | None = None,
    ) -> None:
        super().__init__(scope, kind)
        self.name = f"minus-eins-{kind}"
        self.role = iam.Role(
            self,
            "role",
            assumed_by=iam.ServicePrincipal(  # pyright: ignore[reportArgumentType]
                "lambda.amazonaws.com"
            ),
        )
        logs_group = logs.LogGroup(
            self,
            "logs",
            log_group_name=f"/aws/lambda/{self.name}",
            retention=LOG_RETENTION,
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )
        # A child of the role: whatever depends on the role then waits for these rights, too.
        access = iam.Policy(
            self.role,
            "access",
            statements=[allow(LOGS_WRITE, [logs_group.log_group_arn]), *rights],
        )
        self.role.attach_inline_policy(access)
        self.function = lambda_.Function(
            self,
            "function",
            function_name=self.name,
            runtime=RUNTIME,
            architecture=ARCHITECTURE,
            handler=f"minus_eins.backend.entry.{handler}",
            code=code,
            role=self.role,  # pyright: ignore[reportArgumentType]
            timeout=cdk.Duration.seconds(timeout_s),
            memory_size=memory_mb,
            reserved_concurrent_executions=reserved,
            environment=environment,
            log_group=logs_group,
        )
        # Must not start before its rights exist (role and inline policy).
        self.function.node.add_dependency(self.role)
