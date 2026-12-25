"""Buckets for photos, documents and the app, and the table of analysis jobs."""

import aws_cdk as cdk
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_s3 as s3
from constructs import Construct

from minus_eins.backend import limits
from minus_eins.backend.photos import UPLOAD_PREFIX
from parts.common import private_bucket


class Storage(Construct):
    def __init__(self, scope: Construct, id: str) -> None:
        super().__init__(scope, id)
        region = cdk.Aws.REGION
        # A fixed name, so the upload host for CSP and CORS is known before the bucket exists
        # (otherwise bucket → CORS → CloudFront → headers → bucket would be a cycle). The
        # suffix comes from the stack id, not the account number: the app shows the host.
        stack_guid = cdk.Fn.select(2, cdk.Fn.split("/", cdk.Aws.STACK_ID))
        suffix = cdk.Fn.select(4, cdk.Fn.split("-", stack_guid))
        photos_name = f"minus-eins-photos-{suffix}"
        # Regional virtual-hosted URL: what entry.py signs the upload for (S3_CONFIG).
        self.photos_host = f"https://{photos_name}.s3.{region}.amazonaws.com"
        self.photos = private_bucket(
            self,
            "photos",
            bucket_name=photos_name,
            lifecycle=[
                s3.LifecycleRule(
                    id="photos-expire",
                    prefix=f"{UPLOAD_PREFIX}/",
                    expiration=cdk.Duration.days(limits.PHOTO_EXPIRATION_DAYS),
                    abort_incomplete_multipart_upload_after=cdk.Duration.days(1),
                )
            ],
        )
        self.documents = private_bucket(self, "documents")
        self.app = private_bucket(self, "app")
        self.table = dynamodb.Table(
            self,
            "analyses",
            partition_key=dynamodb.Attribute(name="owner", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute="expires_at",
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )
