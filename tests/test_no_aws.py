"""tests/conftest.py blocks every AWS call: here is the proof that the block holds."""

import boto3
import pytest


def test_aws_is_blocked_in_every_test():
    with pytest.raises(pytest.fail.Exception, match="AWS"):
        boto3.client("bedrock-runtime")


def test_aws_is_blocked_even_through_botocore():
    import botocore.session

    client = botocore.session.get_session().create_client(
        "sts", region_name="eu-central-1", aws_access_key_id="x", aws_secret_access_key="y"
    )
    with pytest.raises(pytest.fail.Exception, match="AWS"):
        client.get_caller_identity()
