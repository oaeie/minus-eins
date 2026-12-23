"""Applies to every test: AWS is unreachable, so a mistake costs an error, not money."""

import boto3
import pytest

AWS_VARIABLES = [
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "AWS_PROFILE",
    "AWS_DEFAULT_PROFILE",
]


@pytest.fixture(autouse=True)
def no_aws(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        pytest.fail(
            "Ein Test wollte AWS aufrufen. Den Client als Parameter übergeben und ersetzen."
        )

    monkeypatch.setattr(boto3, "client", refuse)
    monkeypatch.setattr(boto3.Session, "client", refuse)
    for name in AWS_VARIABLES:
        monkeypatch.delenv(name, raising=False)
