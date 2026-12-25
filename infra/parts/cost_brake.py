"""Cost brake: alarms and budget publish to one topic; a Lambda stops the analysis.

Two locks. The brake Lambda sets the analysis's reserved concurrency to 0 (seconds after an
alarm). At each budget step the budget itself attaches a Bedrock deny to the analysis role,
without our code. Budget data arrive up to a day late, so the alarms on the analysis's own
cost metric (CostUsd, written by telemetry.py) are the fast lock, the budget the safe one.
Release: `uv run minus-eins release-brake` (src/minus_eins/backend/brake.py).
"""

import aws_cdk as cdk
from aws_cdk import aws_budgets as budgets
from aws_cdk import aws_cloudwatch as cloudwatch
from aws_cdk import aws_cloudwatch_actions as cloudwatch_actions
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_sns as sns
from aws_cdk import aws_sns_subscriptions as subscriptions
from constructs import Construct

from minus_eins.backend import brake, telemetry
from parts.common import Function, allow, function_arn, service_role

BUDGET = budgets.CfnBudget
ACTION = budgets.CfnBudgetsAction
COST_PER_HOUR, COST_PER_DAY, ANALYSES_PER_HOUR, BRAKE_ERRORS = brake.ALARMS


class CostBrake(Construct):
    def __init__(
        self,
        scope: Construct,
        id: str,
        *,
        code: lambda_.Code,
        analysis: Function,
        monthly_budget_usd: float,
        steps: tuple[int, ...],
        hourly_share: float,
        daily_share: float,
        hourly_analyses: int,
        alert_email: str | None,
    ) -> None:
        super().__init__(scope, id)
        region, account = cdk.Aws.REGION, cdk.Aws.ACCOUNT_ID
        self.function = Function(
            self,
            "brake",
            code=code,
            handler="brake_handler",
            timeout_s=10,
            memory_mb=128,
            environment={"ANALYSIS_FUNCTION": analysis.name},
            rights=[
                allow(["lambda:PutFunctionConcurrency"], [function_arn(analysis.name)]),
            ],
        )

        # --- Topic: only our budgets and our alarms may publish, only over TLS -------------------
        # Any message means "stop", so who may publish is the whole security of the brake.
        self.topic = sns.Topic(self, "topic", enforce_ssl=True)
        for sid, service, source in (
            ("BudgetsOnly", "budgets.amazonaws.com", f"arn:aws:budgets::{account}:*"),
            (
                "OurAlarmsOnly",
                "cloudwatch.amazonaws.com",
                f"arn:aws:cloudwatch:{region}:{account}:alarm:minus-eins-*",
            ),
        ):
            self.topic.add_to_resource_policy(
                iam.PolicyStatement(
                    sid=sid,
                    principals=[iam.ServicePrincipal(service)],  # pyright: ignore[reportArgumentType]
                    actions=["SNS:Publish"],
                    resources=[self.topic.topic_arn],
                    conditions={
                        "StringEquals": {"aws:SourceAccount": account},
                        "ArnLike": {"aws:SourceArn": source},
                    },
                )
            )
        self.topic.add_subscription(
            subscriptions.LambdaSubscription(
                self.function.function  # pyright: ignore[reportArgumentType]
            )
        )
        if alert_email:
            self.topic.add_subscription(
                subscriptions.EmailSubscription(  # pyright: ignore[reportArgumentType]
                    alert_email
                )
            )

        # --- Alarms: fast, from our own metrics -------------------------------------------------
        def cost(period: cdk.Duration) -> cloudwatch.Metric:
            return cloudwatch.Metric(
                namespace=telemetry.NAMESPACE,
                metric_name="CostUsd",
                dimensions_map={"Function": telemetry.ANALYSIS},
                statistic="Sum",
                period=period,
            )

        hour, day = cdk.Duration.hours(1), cdk.Duration.days(1)
        alarms = {
            COST_PER_HOUR: (cost(hour), monthly_budget_usd * hourly_share),
            COST_PER_DAY: (cost(day), monthly_budget_usd * daily_share),
            ANALYSES_PER_HOUR: (
                analysis.function.metric_invocations(statistic="Sum", period=hour),
                hourly_analyses,
            ),
            # A brake that fails stops nothing: say so by mail, and try once more.
            BRAKE_ERRORS: (
                self.function.function.metric_errors(
                    statistic="Sum", period=cdk.Duration.minutes(5)
                ),
                0,
            ),
        }
        to_brake = cloudwatch_actions.SnsAction(self.topic)  # pyright: ignore[reportArgumentType]
        for name, (metric, threshold) in alarms.items():
            cloudwatch.Alarm(
                self,
                name.removeprefix("minus-eins-"),
                alarm_name=name,  # fixed, so `minus-eins release-brake` finds it
                metric=metric,
                threshold=threshold,
                evaluation_periods=1,
                comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
                treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
            ).add_alarm_action(to_brake)  # pyright: ignore[reportArgumentType]

        # --- Budget: safe, from the bill --------------------------------------------------------
        # Not the budget of stage 1 (created by hand with the CLI): its own name, so both exist.
        budget = BUDGET(
            self,
            "budget",
            budget=BUDGET.BudgetDataProperty(
                budget_name=brake.BRAKE_BUDGET,
                budget_type="COST",
                time_unit="MONTHLY",
                budget_limit=BUDGET.SpendProperty(amount=monthly_budget_usd, unit="USD"),
            ),
            # One notification per step: each reaches the brake Lambda and the mail once a month.
            notifications_with_subscribers=[
                BUDGET.NotificationWithSubscribersProperty(
                    notification=BUDGET.NotificationProperty(
                        comparison_operator="GREATER_THAN",
                        notification_type="ACTUAL",
                        threshold=step,
                        threshold_type="PERCENTAGE",
                    ),
                    subscribers=[
                        BUDGET.SubscriberProperty(
                            address=self.topic.topic_arn, subscription_type="SNS"
                        )
                    ],
                )
                for step in steps
            ],
        )
        # Budgets checks on creation that it may publish: wait for the topic and its policy.
        budget.node.add_dependency(self.topic)

        # Second lock, without our code. A reversed step stays off for the rest of the month,
        # so the next step limits what a release lets through.
        self.deny_bedrock = iam.ManagedPolicy(
            self,
            "deny-bedrock",
            statements=[
                iam.PolicyStatement(effect=iam.Effect.DENY, actions=["bedrock:*"], resources=["*"])
            ],
        )
        # Budgets requires exactly `budget/*` as source (Cost Management docs, confused
        # deputy). The rights below keep it narrow: only this policy, only the analysis role.
        role = service_role(
            self, "action-role", "budgets.amazonaws.com", f"arn:aws:budgets::{account}:budget/*"
        )
        role.attach_inline_policy(
            iam.Policy(
                role,
                "access",
                statements=[
                    # Without this condition the role could attach any policy, even
                    # AdministratorAccess, to the analysis: a way to more rights.
                    allow(
                        ["iam:AttachRolePolicy", "iam:DetachRolePolicy"],
                        [analysis.role.role_arn],
                        ArnEquals={"iam:PolicyARN": self.deny_bedrock.managed_policy_arn},
                    )
                ],
            )
        )
        for step in steps:
            action = ACTION(
                self,
                f"deny-bedrock-at-{step}",
                budget_name=brake.BRAKE_BUDGET,
                action_type="APPLY_IAM_POLICY",
                approval_model="AUTOMATIC",
                notification_type="ACTUAL",
                execution_role_arn=role.role_arn,
                action_threshold=ACTION.ActionThresholdProperty(type="PERCENTAGE", value=step),
                definition=ACTION.DefinitionProperty(
                    iam_action_definition=ACTION.IamActionDefinitionProperty(
                        policy_arn=self.deny_bedrock.managed_policy_arn,
                        roles=[analysis.role.role_name],
                    )
                ),
                subscribers=[ACTION.SubscriberProperty(address=self.topic.topic_arn, type="SNS")],
            )
            # The budget name alone is no reference; the role must have its rights first.
            action.node.add_dependency(budget, role)
