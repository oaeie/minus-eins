"""On-failure destination of the analysis Lambda: what escaped the worker still ends the job.

Lambda sends an invocation record when the function failed (e.g. a timeout) and no retry is
left. The original event is in `requestPayload`. Without this, the job would stay pending and
the app would wait for nothing until its 90 s are over.

A record without `responsePayload` means the function never ran: its reserved concurrency is
0 (cost brake), so Lambda dropped the event. The app then shows "paused", not an error.
"""

from typing import Any

from minus_eins.api import PAUSED, ApiError
from minus_eins.backend import telemetry
from minus_eins.backend.jobs import Conflict, JobStore
from minus_eins.backend.photos import is_id


def handle(jobs: JobStore, record: dict[str, Any]) -> None:
    payload = record.get("requestPayload") or {}
    owner, job_id = payload.get("owner"), payload.get("id")
    if not isinstance(owner, str) or not is_id(job_id):
        return
    if "responsePayload" not in record:
        error = ApiError(code=PAUSED, retryable=False)
    else:
        response = record["responsePayload"] or {}
        message = str(response.get("errorMessage", "")) if isinstance(response, dict) else ""
        timed_out = "timed out" in message.casefold()
        error = ApiError(code="timeout" if timed_out else "internal", retryable=timed_out)
    try:
        jobs.fail(owner, job_id, error)
    except Conflict:
        return  # finished in the meantime
    telemetry.analysis_finished(
        function=telemetry.ANALYSIS, outcome="failed", milliseconds=0, error_code=error.code
    )
