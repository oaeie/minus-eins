"""Evaluation for stage 2: is the right rule among the first search hits?

The search is passed in as a function. Tests pass a fake, later it is `find_rules` with the
Retrieve API. It returns the hits with their scores, best first.

Negative cases (`expected` is `-`) ask for something the waste guide has no rule for. They are
right when no hit reaches the score threshold, because then the app refers instead of guessing.
One search per case is enough for every threshold: `thresholds` recomputes from the stored hits.
"""

import csv
from collections.abc import Callable, Iterable
from pathlib import Path

from pydantic import BaseModel

NO_RULE = "-"


class SearchCase(BaseModel):
    """One row of testset/search-cases.csv. Any of the expected waste types counts as correct.
    No expected waste type: a negative case."""

    query: str
    expected: list[str]

    @property
    def negative(self) -> bool:
        return not self.expected


class Hit(BaseModel):
    waste_type: str
    score: float


class SearchResult(BaseModel):
    case: SearchCase
    found: list[Hit]
    rank: int | None  # 1 = first hit, None = not among the first k (positive cases)
    rejected: bool  # no hit reached the threshold


class SearchReport(BaseModel):
    k: int
    min_score: float
    results: list[SearchResult]

    @property
    def positives(self) -> list[SearchResult]:
        return [r for r in self.results if not r.case.negative]

    @property
    def negatives(self) -> list[SearchResult]:
        return [r for r in self.results if r.case.negative]

    @property
    def correct(self) -> int:
        return sum(1 for r in self.positives if r.rank is not None)

    @property
    def hit_rate(self) -> float:
        """Share of positive cases with the right rule among the first k (recall@k, target 90 %)."""
        return self.correct / len(self.positives) if self.positives else 0.0

    @property
    def mrr(self) -> float:
        """Mean reciprocal rank: 1.0 means the right rule is always first."""
        if not self.positives:
            return 0.0
        return sum(1 / r.rank for r in self.positives if r.rank) / len(self.positives)

    @property
    def rejected_negatives(self) -> int:
        return sum(1 for r in self.negatives if r.rejected)


def load_search_cases(path: Path) -> list[SearchCase]:
    """A row without an expected waste type is a mistake, so it stops the run. A negative case
    says so on purpose with `-`."""
    cases = []
    with path.open(encoding="utf-8-sig", newline="") as file:
        for line, row in enumerate(csv.DictReader(file, delimiter=";"), start=2):
            query = (row.get("query") or "").strip()
            raw = (row.get("expected") or "").strip()
            if not query and not raw:
                continue  # blank line
            if not query or not raw:
                raise ValueError(f"{path.name}, Zeile {line}: query und expected nötig")
            expected = [] if raw == NO_RULE else [e.strip() for e in raw.split("|") if e.strip()]
            cases.append(SearchCase(query=query, expected=expected))
    return cases


def _result(case: SearchCase, found: list[Hit], k: int, min_score: float) -> SearchResult:
    above = [h for h in found if h.score >= min_score][:k]
    expected = {e.casefold() for e in case.expected}
    rank = next(
        (i for i, hit in enumerate(above, start=1) if hit.waste_type.casefold() in expected),
        None,
    )
    return SearchResult(case=case, found=found, rank=rank, rejected=not above)


def evaluate_search(
    cases: list[SearchCase],
    search: Callable[[str], list[Hit]],
    k: int = 5,
    min_score: float = 0.0,
) -> SearchReport:
    if k < 1:
        raise ValueError(f"k muss mindestens 1 sein, nicht {k}")
    results = []
    for case in cases:
        found = sorted(search(case.query), key=lambda h: h.score, reverse=True)
        results.append(_result(case, found, k, min_score))
    return SearchReport(k=k, min_score=min_score, results=results)


def rescore(report: SearchReport, min_score: float) -> SearchReport:
    """The same hits judged at another threshold, without searching again."""
    results = [_result(r.case, r.found, report.k, min_score) for r in report.results]
    return SearchReport(k=report.k, min_score=min_score, results=results)


def thresholds(report: SearchReport, candidates: Iterable[float]) -> list[SearchReport]:
    """One report per threshold: a higher one rejects more negatives and loses positives."""
    return [rescore(report, t) for t in sorted(set(candidates))]
