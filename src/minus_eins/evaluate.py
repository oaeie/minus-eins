"""Compares recognitions with the answers you labelled yourself."""

import csv
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel

from minus_eins.models import HAZARDOUS, Category, Recognition, Usage
from minus_eins.recognize import RecognitionFailed


class Case(BaseModel):
    """One row of testset/cases.csv."""

    file: str
    names: list[str]
    category: Category
    has_battery: bool

    @property
    def is_hazardous(self) -> bool:
        return self.category in HAZARDOUS or self.has_battery


class Result(BaseModel):
    case: Case
    recognition: Recognition | None
    usage: Usage
    error: str = ""

    @property
    def correct(self) -> bool:
        if self.recognition is None:
            return False
        item = self.recognition.item.casefold()
        name_matches = any(n.casefold() in item for n in self.case.names)
        return name_matches and self.recognition.category == self.case.category

    @property
    def missed_hazard(self) -> bool:
        """The expensive mistake: hazardous, but recognised as harmless."""
        return (
            self.case.is_hazardous
            and self.recognition is not None
            and not self.recognition.is_hazardous
        )


class Report(BaseModel):
    model_id: str
    results: list[Result]

    @property
    def correct(self) -> int:
        return sum(r.correct for r in self.results)

    @property
    def missed(self) -> list[Result]:
        return [r for r in self.results if r.missed_hazard]

    def cost(self, price_input: float, price_output: float) -> float:
        """Dollars for the whole run. Prices are per 1 million tokens."""
        tokens_in = sum(r.usage.input_tokens for r in self.results)
        tokens_out = sum(r.usage.output_tokens for r in self.results)
        return (tokens_in * price_input + tokens_out * price_output) / 1_000_000


def load_cases(csv_path: Path) -> list[Case]:
    with csv_path.open(encoding="utf-8-sig", newline="") as file:
        return [
            Case(
                file=row["file"].strip(),
                names=[n.strip() for n in row["names"].split("|") if n.strip()],
                category=Category(row["category"].strip()),
                has_battery=row["has_battery"].strip().casefold() == "yes",
            )
            for row in csv.DictReader(file, delimiter=";")
        ]


def evaluate(
    cases: list[Case],
    model_id: str,
    recognize: Callable[[str], tuple[Recognition, Usage]],
) -> Report:
    results = []
    for case in cases:
        try:
            recognition, usage = recognize(case.file)
            results.append(Result(case=case, recognition=recognition, usage=usage))
        except RecognitionFailed as error:
            results.append(Result(case=case, recognition=None, usage=Usage(), error=str(error)))
    return Report(model_id=model_id, results=results)
