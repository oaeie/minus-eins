"""Evaluation for stage 2: is the right rule among the first search hits?

The search is passed in as a function. Tests pass a fake, later it is `find_rules` with the
Retrieve API. It returns the waste types it found, best first.
"""

import csv
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel


class SearchCase(BaseModel):
    """One row of testset/search-cases.csv. Any of the expected waste types counts as correct."""

    query: str
    expected: list[str]


class SearchResult(BaseModel):
    case: SearchCase
    found: list[str]
    rank: int | None  # 1 = first hit, None = not among the first k


class SearchReport(BaseModel):
    k: int
    results: list[SearchResult]

    @property
    def correct(self) -> int:
        return sum(1 for r in self.results if r.rank is not None)

    @property
    def hit_rate(self) -> float:
        """Share of cases with the right rule among the first k (recall@k, target 90 %)."""
        return self.correct / len(self.results) if self.results else 0.0

    @property
    def mrr(self) -> float:
        """Mean reciprocal rank: 1.0 means the right rule is always first."""
        if not self.results:
            return 0.0
        return sum(1 / r.rank for r in self.results if r.rank) / len(self.results)


def load_search_cases(path: Path) -> list[SearchCase]:
    """A row without an expected waste type could never be right, so it stops the run."""
    cases = []
    with path.open(encoding="utf-8-sig", newline="") as file:
        for line, row in enumerate(csv.DictReader(file, delimiter=";"), start=2):
            query = (row.get("query") or "").strip()
            expected = [e.strip() for e in (row.get("expected") or "").split("|") if e.strip()]
            if not query and not expected:
                continue  # blank line
            if not query or not expected:
                raise ValueError(f"{path.name}, Zeile {line}: query und expected nötig")
            cases.append(SearchCase(query=query, expected=expected))
    return cases


def _rank(case: SearchCase, found: list[str], k: int) -> int | None:
    expected = {e.casefold() for e in case.expected}
    for i, waste_type in enumerate(found[:k], start=1):
        if waste_type.casefold() in expected:
            return i
    return None


def evaluate_search(
    cases: list[SearchCase], search: Callable[[str], list[str]], k: int = 5
) -> SearchReport:
    if k < 1:
        raise ValueError(f"k muss mindestens 1 sein, nicht {k}")
    results = []
    for case in cases:
        found = search(case.query)
        results.append(SearchResult(case=case, found=found, rank=_rank(case, found, k)))
    return SearchReport(k=k, results=results)
