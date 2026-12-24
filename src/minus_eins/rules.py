"""Stage 2: find the rules of the waste guide that fit an item, with the Retrieve API.

Only fields this code knows leave this module. A hit whose text is not exactly one of our own
documents (`documents.write_documents`) is dropped: the knowledge base is data, and a planted
document with extra lines must not reach the model as if it were a rule.
"""

import re
from datetime import date
from typing import Any

from pydantic import BaseModel, Field

# Retrieve accepts more, but nothing longer is an item name or a short description.
MAX_QUERY = 300
DEFAULT_RESULTS = 5

_DOCUMENT = re.compile(
    r"Abfallart: (?P<waste_type>[^\n]+)\nEntsorgungsweg: (?P<disposal>[^\n]+)\n?"
)


class RuleHit(BaseModel):
    """One entry of the waste guide as search found it. `document_id` names it for `check`."""

    document_id: str
    waste_type: str
    disposal: str
    score: float = Field(ge=0)
    as_of: date | None = None
    source: str | None = None


def find_rules(
    client: Any,
    knowledge_base_id: str,
    text: str,
    number_of_results: int = DEFAULT_RESULTS,
    min_score: float = 0.0,
) -> list[RuleHit]:
    """`client` is a bedrock-agent-runtime client, passed in so tests can replace it.

    Hits below `min_score` are left out: no hit at all means referral, not the best bad guess.
    """
    query = " ".join(text.split())
    if not query:
        raise ValueError("Suchtext ist leer")
    response = client.retrieve(
        knowledgeBaseId=knowledge_base_id,
        retrievalQuery={"text": query[:MAX_QUERY]},
        retrievalConfiguration={
            "vectorSearchConfiguration": {"numberOfResults": number_of_results}
        },
    )
    hits = [_hit(result) for result in response.get("retrievalResults", [])]
    found = [h for h in hits if h is not None and h.score >= min_score]
    return sorted(found, key=lambda h: h.score, reverse=True)


def _hit(result: dict[str, Any]) -> RuleHit | None:
    match = _DOCUMENT.fullmatch(result.get("content", {}).get("text", ""))
    metadata = result.get("metadata") or {}
    if match is None or metadata.get("waste_type") != match["waste_type"]:
        return None
    document_id = result.get("documentId") or _s3_uri(result)
    score = result.get("score")
    if not document_id or not isinstance(score, int | float):
        return None
    return RuleHit(
        document_id=document_id,
        waste_type=match["waste_type"],
        disposal=match["disposal"],
        score=max(float(score), 0.0),
        as_of=_date(metadata.get("as_of")),
        source=metadata.get("source") if isinstance(metadata.get("source"), str) else None,
    )


def _s3_uri(result: dict[str, Any]) -> str | None:
    return result.get("location", {}).get("s3Location", {}).get("uri")


def _date(value: object) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
