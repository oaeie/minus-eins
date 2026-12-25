"""cdk-nag (AwsSolutions rules) on every synth: a finding stops `cdk synth` and the tests.

Each rule we knowingly do not follow is acknowledged here, on the smallest construct it
concerns, with the reason. A new resource that breaks a rule therefore fails loudly instead
of slipping through. Reasons are for the reader of the template, so they stay in English.
"""

import aws_cdk as cdk
from cdk_nag import AwsSolutionsChecks
from constructs import IConstruct

# rule → (path below the stack, reason). Paths are construct ids from infra/parts/.
ACKNOWLEDGED: dict[str, list[tuple[str, str]]] = {
    "AwsSolutions-S1": [
        (
            "storage",
            "Demo with one user: no S3 access logs, they would cost and hold personal data.",
        ),
    ],
    "AwsSolutions-DDB3": [
        ("storage/analyses", "Jobs expire by TTL within days; nothing to recover."),
    ],
    "AwsSolutions-APIG1": [
        ("api/default-stage", "No access logs: one user, throttled stage, Lambda logs suffice."),
    ],
    "AwsSolutions-COG1": [
        ("api/users", "14 characters with upper, lower case and digits instead of symbols."),
    ],
    "AwsSolutions-COG2": [
        ("api/users", "One known user, created by the admin; MFA left out for the demo."),
    ],
    "AwsSolutions-COG8": [
        ("api/users", "Lite plan: free up to 10,000 users; Plus costs per user and month."),
    ],
    "AwsSolutions-CFR1": [("delivery/distribution", "No geo restriction needed for a demo.")],
    "AwsSolutions-CFR2": [
        ("delivery/distribution", "No WAF: it costs while idle; API is throttled and needs JWT."),
    ],
    "AwsSolutions-CFR3": [
        ("delivery/distribution", "No access logs: one user, they would cost and hold IPs."),
    ],
    "AwsSolutions-CFR4": [
        (
            "delivery/distribution",
            "Default *.cloudfront.net certificate; TLS minimum not settable.",
        ),
    ],
    "AwsSolutions-L1": [
        ("", "Python 3.14 everywhere (local, CI, Lambda) on purpose; 3.15 is a separate decision."),
    ],
    "AwsSolutions-IAM5": [
        ("backend/api/role", "Writes photos only below uploads/ (presigned POST)."),
        (
            "backend/analysis/role",
            "Reads and deletes only uploads/*; the base model in eu-* regions only through the "
            "EU inference profile (condition); CDK's invoke of the failure function versions.",
        ),
        ("knowledge/role", "Reads only objects of our documents bucket, in our account."),
    ],
}


def _at(stack: cdk.Stack, path: str) -> IConstruct:
    node: IConstruct = stack
    for part in filter(None, path.split("/")):
        node = node.node.find_child(part)
    return node


def check(app: cdk.App, stack: cdk.Stack) -> None:
    cdk.Validations.of(app).add_plugins(AwsSolutionsChecks(app))
    for rule, places in ACKNOWLEDGED.items():
        for path, reason in places:
            cdk.Validations.of(_at(stack, path)).acknowledge(
                cdk.Acknowledgment(id=rule, reason=reason)
            )
