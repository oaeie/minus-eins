"""DynamoDB store, failure destination and the order of the limits."""

import re
from pathlib import Path
from typing import Any

import pytest
from builders import OTHER, OWNER, analysis
from fakes import FakeDynamo

from minus_eins.api import AnalysisStatus, ApiError
from minus_eins.backend import failure, limits
from minus_eins.backend.jobs import Conflict, DynamoJobStore, MemoryJobStore, new_job

JOB = "b" * 32
ROOT = Path(__file__).parent.parent.parent


@pytest.fixture(params=["memory", "dynamo"])
def store(request):
    """Both stores must behave the same: the handler tests use the memory one."""
    return MemoryJobStore() if request.param == "memory" else DynamoJobStore(FakeDynamo(), "t")


def created(store) -> None:
    store.create(new_job(OWNER, JOB, upload_id=None, description="Stuhl"))


def test_create_twice_conflicts(store):
    created(store)
    with pytest.raises(Conflict):
        created(store)


def test_job_is_found_only_with_its_owner(store):
    created(store)
    assert store.get(OWNER, JOB) is not None
    assert store.get(OTHER, JOB) is None


def test_finish_only_once(store):
    created(store)
    store.finish(OWNER, JOB, analysis(JOB))
    with pytest.raises(Conflict):
        store.fail(OWNER, JOB, ApiError(code="timeout", retryable=True))
    assert store.get(OWNER, JOB).status == AnalysisStatus.DONE


def test_decide_needs_a_finished_job_and_keeps_the_first_decision(store):
    created(store)
    with pytest.raises(Conflict):
        store.decide(OWNER, JOB, True)
    store.finish(OWNER, JOB, analysis(JOB))
    store.decide(OWNER, JOB, True)
    store.decide(OWNER, JOB, True)  # same again: fine
    with pytest.raises(Conflict):
        store.decide(OWNER, JOB, False)
    assert store.get(OWNER, JOB).approved is True


def test_dynamo_item_has_key_ttl_and_strongly_consistent_reads():
    client = FakeDynamo()
    store = DynamoJobStore(client, "analyses")
    created(store)
    store.get(OWNER, JOB)
    put = client.calls[0][1]
    assert put["TableName"] == "analyses"
    assert put["Item"]["owner"] == {"S": OWNER} and put["Item"]["id"] == {"S": JOB}
    assert int(put["Item"]["expires_at"]["N"]) > 0
    assert client.calls[1][1]["ConsistentRead"] is True


def test_dynamo_body_naming_another_owner_is_not_handed_out():
    client = FakeDynamo()
    store = DynamoJobStore(client, "t")
    created(store)
    item = client.items[(OWNER, JOB)]
    item["body"] = {"S": item["body"]["S"].replace(OWNER, OTHER)}
    assert store.get(OWNER, JOB) is None


def test_other_dynamo_errors_are_not_hidden():
    from fakes import client_error

    class Broken(FakeDynamo):
        def put_item(self, **kwargs: Any) -> None:
            raise client_error("AccessDeniedException")

    with pytest.raises(Exception, match="AccessDenied"):
        created(DynamoJobStore(Broken(), "t"))


# --- On-failure destination --------------------------------------------------------------------


def record(message: str, owner: str = OWNER, job_id: str = JOB) -> dict[str, Any]:
    return {
        "version": "1.0",
        "requestContext": {"condition": "RetriesExhausted", "approximateInvokeCount": 1},
        "requestPayload": {"owner": owner, "id": job_id},
        "responseContext": {"statusCode": 200, "functionError": "Unhandled"},
        "responsePayload": {"errorMessage": message, "errorType": "Error"},
    }


def test_timeout_ends_the_job_as_retryable():
    jobs = MemoryJobStore()
    created(jobs)
    failure.handle(jobs, record("2026-12-24 Task timed out after 75.00 seconds"))
    job = jobs.get(OWNER, JOB)
    assert job is not None and job.status == AnalysisStatus.FAILED
    assert (job.error.code, job.error.retryable) == ("timeout", True)  # type: ignore[union-attr]


def test_other_crash_is_not_retryable():
    jobs = MemoryJobStore()
    created(jobs)
    failure.handle(jobs, record("MemoryError"))
    assert jobs.get(OWNER, JOB).error.code == "internal"  # type: ignore[union-attr]


def test_an_event_the_brake_dropped_ends_the_job_as_paused():
    """Reserved concurrency 0: Lambda never ran the function, so there is no response."""
    jobs = MemoryJobStore()
    created(jobs)
    dropped = {
        k: v for k, v in record("").items() if k not in ("responseContext", "responsePayload")
    }
    failure.handle(jobs, {**dropped, "requestContext": {"condition": "EventAgeExceeded"}})
    assert (jobs.get(OWNER, JOB).error.code, jobs.get(OWNER, JOB).error.retryable) == (  # type: ignore[union-attr]
        "paused",
        False,
    )


def test_failure_after_success_changes_nothing():
    jobs = MemoryJobStore()
    created(jobs)
    jobs.finish(OWNER, JOB, analysis(JOB))
    failure.handle(jobs, record("Task timed out"))
    assert jobs.get(OWNER, JOB).status == AnalysisStatus.DONE  # type: ignore[union-attr]


def test_malformed_record_is_ignored():
    jobs = MemoryJobStore()
    failure.handle(jobs, {"requestPayload": {"owner": OWNER, "id": "../x"}})
    failure.handle(jobs, {})


# --- Limits ------------------------------------------------------------------------------------


def test_waits_are_in_order():
    one_bedrock_call = limits.BEDROCK_CONNECT_TIMEOUT_S + limits.BEDROCK_READ_TIMEOUT_S
    assert one_bedrock_call < limits.ANALYSIS_LAMBDA_TIMEOUT_S < limits.APP_WAIT_S
    assert limits.API_LAMBDA_TIMEOUT_S < limits.API_GATEWAY_LIMIT_S


def test_app_waits_as_long_as_the_backend_assumes():
    client = (ROOT / "app" / "src" / "api" / "client.ts").read_text(encoding="utf-8")
    found = re.search(r"timeoutMs = ([\d_]+)", client)
    assert found is not None
    assert int(found[1].replace("_", "")) == limits.APP_WAIT_S * 1000


def test_retry_after_is_within_what_the_contract_allows():
    assert 100 <= limits.RETRY_AFTER_MS <= 10_000
