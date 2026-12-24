"""Photos in S3: the app uploads straight to S3, the analysis reads once and deletes.

The server makes every key from the caller's id and an upload id it issued itself; the client
never names a key. An upload id of another user therefore points into the caller's own folder,
where nothing is.
"""

import re
import uuid
from typing import Any, TypeGuard

from botocore.exceptions import ClientError

from minus_eins.api import UploadTarget
from minus_eins.backend.limits import PHOTO_MAX_BYTES, UPLOAD_URL_EXPIRES_S

UPLOAD_PREFIX = "uploads"
_ID = re.compile(r"[0-9a-f]{32}")


class PhotoMissing(Exception):
    """No photo under this upload id, or larger than allowed."""


def is_id(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def new_id() -> str:
    return uuid.uuid4().hex


def photo_key(owner: str, upload_id: str) -> str:
    if not is_id(upload_id):
        raise ValueError("ungültige upload_id")
    return f"{UPLOAD_PREFIX}/{owner}/{upload_id}.jpg"


class PhotoBucket:
    def __init__(self, client: Any, bucket: str) -> None:
        self.client = client
        self.bucket = bucket

    def upload_target(self, owner: str) -> UploadTarget:
        """Presigned POST: S3 itself refuses another key, type or size."""
        upload_id = new_id()
        key = photo_key(owner, upload_id)
        post = self.client.generate_presigned_post(
            Bucket=self.bucket,
            Key=key,
            Fields={"Content-Type": "image/jpeg"},
            Conditions=[
                {"Content-Type": "image/jpeg"},
                ["content-length-range", 1, PHOTO_MAX_BYTES],
            ],
            ExpiresIn=UPLOAD_URL_EXPIRES_S,
        )
        return UploadTarget(url=post["url"], fields=post["fields"], upload_id=upload_id)

    def take(self, owner: str, upload_id: str) -> bytes:
        """Reads the photo and deletes it: after the analysis nobody needs it any more."""
        key = photo_key(owner, upload_id)
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in ("NoSuchKey", "404", "AccessDenied"):
                raise PhotoMissing(upload_id) from error
            raise
        try:
            if response.get("ContentLength", 0) > PHOTO_MAX_BYTES:
                raise PhotoMissing(upload_id)
            data = response["Body"].read(PHOTO_MAX_BYTES + 1)
            if len(data) > PHOTO_MAX_BYTES:
                raise PhotoMissing(upload_id)
            return data
        finally:
            self.client.delete_object(Bucket=self.bucket, Key=key)
