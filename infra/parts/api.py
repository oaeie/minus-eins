"""Login and HTTP API: one Cognito user, every route needs its token."""

import aws_cdk as cdk
from aws_cdk import aws_apigatewayv2 as apigw
from aws_cdk import aws_apigatewayv2_authorizers as authorizers
from aws_cdk import aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_cognito as cognito
from aws_cdk import aws_lambda as lambda_
from constructs import Construct

from minus_eins.backend import limits

ROUTES = (
    (apigw.HttpMethod.POST, "/api/upload-target"),
    (apigw.HttpMethod.POST, "/api/analysis"),
    (apigw.HttpMethod.GET, "/api/analysis/{id}"),
    (apigw.HttpMethod.POST, "/api/decision"),
)


class Api(Construct):
    def __init__(
        self, scope: Construct, id: str, *, handler: lambda_.Function, burst: int, rate: float
    ) -> None:
        super().__init__(scope, id)
        self.users = cognito.UserPool(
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
        self.client = self.users.add_client(
            "app-client",
            generate_secret=False,  # a browser cannot keep a secret
            disable_o_auth=True,  # no hosted UI: login only by SRP from the app
            auth_flows=cognito.AuthFlow(user_srp=True),
            prevent_user_existence_errors=True,
            access_token_validity=cdk.Duration.hours(1),
            id_token_validity=cdk.Duration.hours(1),
            refresh_token_validity=cdk.Duration.days(7),
        )

        self.http_api = apigw.HttpApi(self, "http-api", create_default_stage=False)
        # A JWT authorizer for this pool; the audience is our app client only.
        authorizer = authorizers.HttpUserPoolAuthorizer(
            "cognito",
            self.users,
            user_pool_clients=[self.client],
        )
        integration = integrations.HttpLambdaIntegration(
            "lambda",
            handler,  # pyright: ignore[reportArgumentType]
            payload_format_version=apigw.PayloadFormatVersion.VERSION_2_0,
            timeout=cdk.Duration.seconds(limits.API_LAMBDA_TIMEOUT_S + 2),
        )
        for method, path in ROUTES:
            self.http_api.add_routes(
                path=path, methods=[method], integration=integration, authorizer=authorizer
            )
        apigw.HttpStage(
            self,
            "default-stage",
            http_api=self.http_api,
            stage_name="$default",
            auto_deploy=True,
            throttle=apigw.ThrottleSettings(burst_limit=burst, rate_limit=rate),
        )
