"""Small builders for analyses, shared by the backend tests."""

from minus_eins.api import Analysis
from minus_eins.check import CheckResult, Status
from minus_eins.models import (
    Action,
    Category,
    Condition,
    Confidence,
    Proposal,
    Recognition,
)

OWNER = "0f8e6c1a-aaaa-4bbb-8ccc-dddd1111eeee"
OTHER = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"


def recognition(item: str = "Holzstuhl", category: Category = Category.FURNITURE) -> Recognition:
    return Recognition(
        item=item,
        category=category,
        condition=Condition.USED,
        has_battery=False,
        confidence=Confidence.HIGH,
    )


def analysis(job_id: str, status: Status = Status.APPROVAL_POSSIBLE) -> Analysis:
    return Analysis(
        id=job_id,
        recognition=recognition(),
        proposal=Proposal(action=Action.DONATE, reasoning="Gut erhalten."),
        check=CheckResult(status=status, reason="Grund."),
    )
