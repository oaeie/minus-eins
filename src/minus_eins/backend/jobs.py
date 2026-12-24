"""One analysis job per request, stored in DynamoDB under the caller's id.

The key is (owner, id). A read always names both, so a job of another user is not found: there
is no code path that could hand it out (protection against IDOR, insecure direct object
reference). Status changes are conditional writes, so a second run or a late retry cannot
overwrite a finished job.
"""

import time
from typing import Any, Protocol

from botocore.exceptions import ClientError
from pydantic import BaseModel

from minus_eins.api import Analysis, AnalysisState, AnalysisStatus, ApiError
from minus_eins.backend.limits import JOB_TTL, RETRY_AFTER_MS


class Job(BaseModel):
    owner: str
    id: str
    status: AnalysisStatus = AnalysisStatus.PENDING
    upload_id: str | None = None
    description: str | None = None
    analysis: Analysis | None = None
    error: ApiError | None = None
    approved: bool | None = None  # the user's decision, once made
    expires_at: int  # epoch seconds, the TTL attribute

    def state(self) -> AnalysisState:
        """What the app may see: never owner, upload id or the typed description."""
        return AnalysisState(
            id=self.id,
            status=self.status,
            analysis=self.analysis,
            error=self.error,
            retry_after_ms=RETRY_AFTER_MS,
        )


def new_job(owner: str, job_id: str, *, upload_id: str | None, description: str | None) -> Job:
    expires = int(time.time() + JOB_TTL.total_seconds())
    return Job(
        owner=owner, id=job_id, upload_id=upload_id, description=description, expires_at=expires
    )


class Conflict(Exception):
    """The job is not in the state the write expects, e.g. finished already."""


class JobStore(Protocol):
    def create(self, job: Job) -> None: ...
    def get(self, owner: str, job_id: str) -> Job | None: ...
    def finish(self, owner: str, job_id: str, analysis: Analysis) -> None: ...
    def fail(self, owner: str, job_id: str, error: ApiError) -> None: ...
    def decide(self, owner: str, job_id: str, approved: bool) -> None: ...


class MemoryJobStore:
    """The same conditions as DynamoJobStore, in a dict. For tests and local runs."""

    def __init__(self) -> None:
        self.jobs: dict[tuple[str, str], Job] = {}

    def create(self, job: Job) -> None:
        if (job.owner, job.id) in self.jobs:
            raise Conflict(job.id)
        self.jobs[(job.owner, job.id)] = job.model_copy(deep=True)

    def get(self, owner: str, job_id: str) -> Job | None:
        job = self.jobs.get((owner, job_id))
        return job.model_copy(deep=True) if job else None

    def _pending(self, owner: str, job_id: str) -> Job:
        job = self.jobs.get((owner, job_id))
        if job is None or job.status != AnalysisStatus.PENDING:
            raise Conflict(job_id)
        return job

    def finish(self, owner: str, job_id: str, analysis: Analysis) -> None:
        job = self._pending(owner, job_id)
        job.status, job.analysis = AnalysisStatus.DONE, analysis

    def fail(self, owner: str, job_id: str, error: ApiError) -> None:
        job = self._pending(owner, job_id)
        job.status, job.error = AnalysisStatus.FAILED, error

    def decide(self, owner: str, job_id: str, approved: bool) -> None:
        job = self.jobs.get((owner, job_id))
        if job is None or job.status != AnalysisStatus.DONE:
            raise Conflict(job_id)
        if job.approved is not None and job.approved != approved:
            raise Conflict(job_id)
        job.approved = approved


_PENDING = {":pending": {"S": AnalysisStatus.PENDING.value}}


class DynamoJobStore:
    """Table with partition key `owner` and sort key `id`, TTL on `expires_at`.

    The job is one JSON document in `body`, beside the few attributes conditions need.
    """

    def __init__(self, client: Any, table: str) -> None:
        self.client = client
        self.table = table

    def _key(self, owner: str, job_id: str) -> dict[str, Any]:
        return {"owner": {"S": owner}, "id": {"S": job_id}}

    def _write(self, **request: Any) -> None:
        try:
            self.client.update_item(TableName=self.table, **request)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise Conflict(request["Key"]["id"]["S"]) from error
            raise

    def create(self, job: Job) -> None:
        try:
            self.client.put_item(
                TableName=self.table,
                Item={
                    **self._key(job.owner, job.id),
                    "status": {"S": job.status.value},
                    "body": {"S": job.model_dump_json()},
                    "expires_at": {"N": str(job.expires_at)},
                },
                ConditionExpression="attribute_not_exists(id)",
            )
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise Conflict(job.id) from error
            raise

    def get(self, owner: str, job_id: str) -> Job | None:
        response = self.client.get_item(
            TableName=self.table, Key=self._key(owner, job_id), ConsistentRead=True
        )
        item = response.get("Item")
        if not item:
            return None
        job = Job.model_validate_json(item["body"]["S"])
        # The key is the truth: a body that names someone else is not this caller's job.
        if (job.owner, job.id) != (owner, job_id):
            return None
        return job

    def _replace(
        self,
        owner: str,
        job_id: str,
        change: dict[str, Any],
        condition: str,
        values: dict[str, Any],
    ) -> None:
        job = self.get(owner, job_id)
        if job is None:
            raise Conflict(job_id)
        updated = job.model_copy(update=change)
        self._write(
            Key=self._key(owner, job_id),
            UpdateExpression="SET #status = :status, body = :body",
            ConditionExpression=condition,
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={
                ":status": {"S": updated.status.value},
                ":body": {"S": updated.model_dump_json()},
                **values,
            },
        )

    def finish(self, owner: str, job_id: str, analysis: Analysis) -> None:
        self._replace(
            owner,
            job_id,
            {"status": AnalysisStatus.DONE, "analysis": analysis},
            "#status = :pending",
            _PENDING,
        )

    def fail(self, owner: str, job_id: str, error: ApiError) -> None:
        self._replace(
            owner,
            job_id,
            {"status": AnalysisStatus.FAILED, "error": error},
            "#status = :pending",
            _PENDING,
        )

    def decide(self, owner: str, job_id: str, approved: bool) -> None:
        job = self.get(owner, job_id)
        if job is None or job.status != AnalysisStatus.DONE:
            raise Conflict(job_id)
        if job.approved is not None:
            if job.approved != approved:
                raise Conflict(job_id)
            return  # the same decision again: nothing to do
        updated = job.model_copy(update={"approved": approved})
        self._write(
            Key=self._key(owner, job_id),
            UpdateExpression="SET body = :body, approved = :approved",
            ConditionExpression="#status = :done AND attribute_not_exists(approved)",
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={
                ":body": {"S": updated.model_dump_json()},
                ":approved": {"BOOL": approved},
                ":done": {"S": AnalysisStatus.DONE.value},
            },
        )

