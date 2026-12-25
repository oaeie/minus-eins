"""CloudFront: the app from its bucket, /api/* to API Gateway, security headers on both."""

import aws_cdk as cdk
from aws_cdk import aws_apigatewayv2 as apigw
from aws_cdk import aws_cloudfront as cloudfront
from aws_cdk import aws_cloudfront_origins as origins
from aws_cdk import aws_s3 as s3
from constructs import Construct

from parts.storage import Storage

CF = cloudfront


def content_security_policy(photos_host: str) -> str:
    """The browser may talk only to us, to the photo bucket (upload) and to Cognito (login)."""
    return "; ".join(
        [
            "default-src 'self'",
            "img-src 'self' blob:",
            f"connect-src 'self' {photos_host} https://cognito-idp.{cdk.Aws.REGION}.amazonaws.com",
            "object-src 'none'",
            "base-uri 'none'",
            "form-action 'none'",
            "frame-ancestors 'none'",
        ]
    )


class Delivery(Construct):
    def __init__(
        self, scope: Construct, id: str, *, storage: Storage, http_api: apigw.HttpApi
    ) -> None:
        super().__init__(scope, id)
        headers = CF.ResponseHeadersPolicy(
            self,
            "security-headers",
            security_headers_behavior=CF.ResponseSecurityHeadersBehavior(
                content_security_policy=CF.ResponseHeadersContentSecurityPolicy(
                    content_security_policy=content_security_policy(storage.photos_host),
                    override=True,
                ),
                strict_transport_security=CF.ResponseHeadersStrictTransportSecurity(
                    access_control_max_age=cdk.Duration.days(730),
                    include_subdomains=True,
                    override=True,
                ),
                content_type_options=CF.ResponseHeadersContentTypeOptions(override=True),
                frame_options=CF.ResponseHeadersFrameOptions(
                    frame_option=CF.HeadersFrameOption.DENY, override=True
                ),
                referrer_policy=CF.ResponseHeadersReferrerPolicy(
                    referrer_policy=CF.HeadersReferrerPolicy.NO_REFERRER, override=True
                ),
            ),
        )
        self.distribution = CF.Distribution(
            self,
            "distribution",
            default_root_object="index.html",
            price_class=CF.PriceClass.PRICE_CLASS_100,
            # OAC plus a bucket policy that admits only this distribution, both from CDK.
            default_behavior=CF.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_control(storage.app),
                viewer_protocol_policy=CF.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                cache_policy=CF.CachePolicy.CACHING_OPTIMIZED,
                response_headers_policy=headers,
            ),
            additional_behaviors={
                "/api/*": CF.BehaviorOptions(
                    origin=origins.HttpOrigin(
                        cdk.Fn.parse_domain_name(http_api.api_endpoint),
                        protocol_policy=CF.OriginProtocolPolicy.HTTPS_ONLY,
                    ),
                    viewer_protocol_policy=CF.ViewerProtocolPolicy.HTTPS_ONLY,
                    allowed_methods=CF.AllowedMethods.ALLOW_ALL,
                    cache_policy=CF.CachePolicy.CACHING_DISABLED,
                    # Forwards the Authorization header to API Gateway, but not the Host header.
                    origin_request_policy=CF.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
                    response_headers_policy=headers,
                )
            },
        )
        self.url = f"https://{self.distribution.distribution_domain_name}"
        # The browser uploads photos straight to S3, and only from the app.
        storage.photos.add_cors_rule(
            allowed_methods=[s3.HttpMethods.POST], allowed_origins=[self.url], max_age=300
        )
