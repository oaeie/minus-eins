"""The tools of the agent and the limits they run under, independent of the agent framework.

Every tool only reads, and every tool result holds known fields only. The proposal does not
carry the model's own citation: `submit_proposal` names a `document_id` from an earlier
`find_rules` call, and the citation is copied from that hit. `check` then verifies it again.
"""

import csv
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from minus_eins.models import Action, Citation, DisposalRoute, Proposal, Recognition, Usage
from minus_eins.rules import RuleHit

MAX_TOOL_CALLS = 6  # search, maybe a second search, points, listing, proposal, one spare
MAX_MODEL_CALLS = MAX_TOOL_CALLS + 1
MAX_QUESTION = 200

NO_PROPOSAL = "Der Agent hat keinen Vorschlag gemacht."


class CollectionPoint(BaseModel):
    """Where to bring an item. From the city's pages, never from the model."""

    name: str
    route: DisposalRoute
    address: str
    opening_hours: str
    as_of: str


class CollectionPoints(Protocol):
    def for_route(self, route: DisposalRoute) -> list[CollectionPoint]: ...


class CsvCollectionPoints:
    """`data/collection-points.csv` with the columns of CollectionPoint (DynamoDB in stage 4)."""

    def __init__(self, path: Path) -> None:
        with path.open(encoding="utf-8", newline="") as file:
            rows = csv.DictReader(file, delimiter=";")
            self.points = [CollectionPoint.model_validate(row) for row in rows]

    def for_route(self, route: DisposalRoute) -> list[CollectionPoint]:
        return [p for p in self.points if p.route == route]


class Listing(BaseModel):
    """A draft for a classified ad. Shown to the user, never posted by the app."""

    title: str = Field(min_length=3, max_length=60)
    text: str = Field(min_length=10, max_length=500)


@dataclass
class Outcome:
    proposal: Proposal
    hits: list[RuleHit] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    question: str | None = None
    listing: Listing | None = None
    stopped: str | None = None  # why there is no proposal: question, limit, no_proposal


def _refuse(reason: str) -> dict[str, Any]:
    """An error the model can read and correct. German, because the model works in German."""
    return {"fehler": reason}


@dataclass
class AgentSession:
    recognition: Recognition
    search: Callable[[str], list[RuleHit]]
    points: CollectionPoints
    # True if a text from search may reach the model; later ApplyGuardrail (guardrail.py).
    screen: Callable[[str], bool] = lambda _: True
    calls: int = 0
    hits: dict[str, RuleHit] = field(default_factory=dict)
    proposal: Proposal | None = None
    question: str | None = None
    listing: Listing | None = None

    @property
    def finished(self) -> bool:
        return self.proposal is not None or self.question is not None

    @property
    def exhausted(self) -> bool:
        return self.calls >= MAX_TOOL_CALLS

    def _count(self) -> dict[str, Any] | None:
        if self.finished:
            return _refuse("Der Vorschlag ist schon abgegeben.")
        if self.exhausted:
            return _refuse("Keine weiteren Werkzeugaufrufe möglich.")
        self.calls += 1
        return None

    # --- Tools ----------------------------------------------------------------------------------

    def find_rules(self, query: str) -> dict[str, Any]:
        if refused := self._count():
            return refused
        try:
            found = self.search(query)
        except ValueError:
            return _refuse("Suchtext ist leer.")
        allowed = [h for h in found if self.screen(f"{h.waste_type}: {h.disposal}")]
        self.hits.update({h.document_id: h for h in allowed})
        return {
            "treffer": [
                {
                    "document_id": h.document_id,
                    "abfallart": h.waste_type,
                    "entsorgungsweg": h.disposal,
                    "score": round(h.score, 2),
                }
                for h in allowed
            ]
        }

    def find_collection_points(self, route: str) -> dict[str, Any]:
        if refused := self._count():
            return refused
        try:
            known = DisposalRoute(route)
        except ValueError:
            return _refuse(f"Unbekannter Weg. Erlaubt: {', '.join(r.value for r in DisposalRoute)}")
        return {
            "annahmestellen": [
                p.model_dump(include={"name", "address", "opening_hours", "as_of"})
                for p in self.points.for_route(known)
            ]
        }

    def ask_question(self, question: str) -> dict[str, Any]:
        # A question ends the session, so there is never a second one.
        if refused := self._count():
            return refused
        text = " ".join(question.split())
        if not 5 <= len(text) <= MAX_QUESTION:
            return _refuse(f"Die Frage muss 5 bis {MAX_QUESTION} Zeichen lang sein.")
        self.question = text
        return {"ok": True}

    def draft_listing(self, title: str, text: str) -> dict[str, Any]:
        if refused := self._count():
            return refused
        try:
            self.listing = Listing(title=title, text=text)
        except ValidationError:
            return _refuse("Titel 3 bis 60, Text 10 bis 500 Zeichen.")
        return {"ok": True, "hinweis": "Nur ein Entwurf, nichts wird eingestellt."}

    def submit_proposal(
        self,
        action: str,
        reasoning: str,
        disposal_route: str | None = None,
        document_id: str | None = None,
    ) -> dict[str, Any]:
        if refused := self._count():
            return refused
        try:
            chosen = Action(action)
            route = DisposalRoute(disposal_route) if disposal_route else None
        except ValueError:
            return _refuse("Unbekannte Aktion oder unbekannter Weg.")
        citation = None
        if document_id:
            hit = self.hits.get(document_id)
            if hit is None:
                return _refuse("document_id stammt nicht aus find_rules.")
            # Copied from the hit, so the model's wording cannot change the city's text.
            citation = Citation(
                waste_type=hit.waste_type,
                disposal=hit.disposal,
                source=hit.source or hit.document_id,
            )
        try:
            self.proposal = Proposal(
                action=chosen, disposal_route=route, citation=citation, reasoning=reasoning
            )
        except ValidationError:
            return _refuse("Begründung 2 bis 500 Zeichen.")
        return {"ok": True}

    # --- Result ---------------------------------------------------------------------------------

    def outcome(self, usage: Usage) -> Outcome:
        """Without a proposal, a disposal proposal without route: `check` refers it."""
        proposal = self.proposal or Proposal(action=Action.DISPOSE, reasoning=NO_PROPOSAL)
        if self.proposal is not None:
            stopped = None
        elif self.question is not None:
            stopped = "question"
        else:
            stopped = "limit" if self.exhausted else "no_proposal"
        return Outcome(
            proposal=proposal,
            hits=list(self.hits.values()),
            usage=usage,
            question=self.question,
            listing=self.listing,
            stopped=stopped,
        )
