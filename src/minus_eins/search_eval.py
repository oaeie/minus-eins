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
        return self.correct / len(self.results) if self.results else 0.0


def load_search_cases(path: Path) -> list[SearchCase]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return [
            SearchCase(
                query=row["query"].strip(),
                expected=[e.strip() for e in row["expected"].split("|") if e.strip()],
            )
            for row in csv.DictReader(file, delimiter=";")
        ]


def _rank(case: SearchCase, found: list[str], k: int) -> int | None:
    expected = {e.casefold() for e in case.expected}
    for i, waste_type in enumerate(found[:k], start=1):
        if waste_type.casefold() in expected:
            return i
    return None


def evaluate_search(
    cases: list[SearchCase], search: Callable[[str], list[str]], k: int = 5
) -> SearchReport:
    results = []
    for case in cases:
        found = search(case.query)
        results.append(SearchResult(case=case, found=found, rank=_rank(case, found, k)))
    return SearchReport(k=k, results=results)
