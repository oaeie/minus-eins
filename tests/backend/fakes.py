"""Stand-ins for the AWS clients the backend uses. They record calls and answer like AWS."""

from io import BytesIO
from typing import Any

from botocore.exceptions import ClientError


def client_error(code: str, operation: str = "Op") -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": code}}, operation)


class FakeS3:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.deleted: list[str] = []
        self.presigned: list[dict[str, Any]] = []

    def generate_presigned_post(self, **kwargs: Any) -> dict[str, Any]:
        self.presigned.append(kwargs)
        fields = {**kwargs["Fields"], "key": kwargs["Key"], "policy": "signiert"}
        return {"url": f"https://{kwargs['Bucket']}.s3.invalid/", "fields": fields}

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:  # noqa: N803 - AWS names
        if Key not in self.objects:
            raise client_error("NoSuchKey", "GetObject")
        data = self.objects[Key]
        return {"ContentLength": len(data), "Body": BytesIO(data)}

    def delete_object(self, Bucket: str, Key: str) -> None:  # noqa: N803
        self.deleted.append(Key)
        self.objects.pop(Key, None)


class FakeDynamo:
    """Understands exactly the condition expressions DynamoJobStore writes, nothing else."""

    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict[str, Any]] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    @staticmethod
    def _key(key: dict[str, Any]) -> tuple[str, str]:
        return key["owner"]["S"], key["id"]["S"]

    def put_item(self, **kwargs: Any) -> None:
        self.calls.append(("put_item", kwargs))
        key = self._key(kwargs["Item"])
        assert kwargs["ConditionExpression"] == "attribute_not_exists(id)"
        if key in self.items:
            raise client_error("ConditionalCheckFailedException", "PutItem")
        self.items[key] = dict(kwargs["Item"])

    def get_item(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("get_item", kwargs))
        item = self.items.get(self._key(kwargs["Key"]))
        return {"Item": dict(item)} if item else {}

    def update_item(self, **kwargs: Any) -> None:
        self.calls.append(("update_item", kwargs))
        key = self._key(kwargs["Key"])
        item = self.items.get(key)
        values = kwargs["ExpressionAttributeValues"]
        condition = kwargs["ConditionExpression"]
        if condition == "#status = :pending":
            ok = item is not None and item["status"] == values[":pending"]
        elif condition == "#status = :done AND attribute_not_exists(approved)":
            ok = item is not None and item["status"] == values[":done"] and "approved" not in item
        else:
            raise AssertionError(f"unbekannte Bedingung: {condition}")
        if not ok:
            raise client_error("ConditionalCheckFailedException", "UpdateItem")
        assert item is not None
        if ":status" in values:
            item["status"] = values[":status"]
        if ":approved" in values:
            item["approved"] = values[":approved"]
        item["body"] = values[":body"]
