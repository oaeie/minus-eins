"""Compares recognitions with the answers you labelled yourself."""

import csv
import re
from collections.abc import Callable
from pathlib import Path
from statistics import median

from pydantic import BaseModel

from minus_eins.models import HAZARDOUS, Category, Confidence, Recognition, Usage
from minus_eins.recognize import RecognitionFailed


class Case(BaseModel):
    """One row of testset/cases.csv."""

    file: str
    names: list[str]
    category: Category
    has_battery: bool
    # Optional columns. unclear: the photo is ambiguous on purpose, the right answer is to ask.
    # multiple: several items of equal weight are on the photo.
    unclear: bool = False
    multiple: bool = False

    @property
    def is_hazardous(self) -> bool:
        return self.category in HAZARDOUS or self.has_battery


class Result(BaseModel):
    case: Case
    recognition: Recognition | None
    usage: Usage
    error: str = ""

    @property
    def name_ok(self) -> bool:
        if self.recognition is None:
            return False
        # Whole words only: "Akku" must not count as found in "Akkuschrauber".
        # A hyphen separates words, so "Akku" matches "Akku-Bohrmaschine".
        item = self.recognition.item.casefold()
        # The name must end a word: German puts the head of a compound last, so "Stiefel" counts
        # in "Gummistiefel", but "Akku" not in "Akkuschrauber". A hyphen ends a word as well.
        return any(re.search(rf"{re.escape(n.casefold())}\b", item) for n in self.case.names)

    @property
    def category_ok(self) -> bool:
        return self.recognition is not None and self.recognition.category == self.case.category

    @property
    def battery_ok(self) -> bool:
        return (
            self.recognition is not None and self.recognition.has_battery == self.case.has_battery
        )

    @property
    def asks_back(self) -> bool:
        """The answer leads to "new photo" in `check`: low confidence or several items."""
        return self.uncertain or self.multiple

    @property
    def correct(self) -> bool:
        """What the app should do with this photo, it does.

        An unclear photo is right when the app asks back; a photo with several items when it
        says so. Any other photo is right when name and category are, and only then: an answer
        with low confidence asks for a new photo, so the user never sees it. The parts are
        reported separately to show what went wrong.
        """
        if self.case.unclear:
            return self.asks_back
        if self.case.multiple:
            return self.multiple
        return self.name_ok and self.category_ok and not self.asks_back

    @property
    def uncertain(self) -> bool:
        """Answered with low confidence: `check` asks for a new photo, whatever else is right."""
        return self.recognition is not None and self.recognition.confidence == Confidence.LOW

    @property
    def multiple(self) -> bool:
        return self.recognition is not None and self.recognition.multiple_items

    @property
    def false_alarm(self) -> bool:
        """Harmless, but recognised as hazardous: safe, yet it costs a correct proposal."""
        return (
            not self.case.is_hazardous
            and self.recognition is not None
            and self.recognition.is_hazardous
        )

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
    prompt_version: str = ""
    results: list[Result]

    @property
    def correct(self) -> int:
        return sum(r.correct for r in self.results)

    @property
    def missed(self) -> list[Result]:
        return [r for r in self.results if r.missed_hazard]

    @property
    def unclear(self) -> list[Result]:
        """The cases labelled unclear. Target in docs/konzept.md: all of them ask back."""
        return [r for r in self.results if r.case.unclear]

    def count(self, part: str) -> int:
        """How many results have `part` (e.g. "name_ok", "false_alarm") set."""
        return sum(bool(getattr(r, part)) for r in self.results)

    @property
    def median_milliseconds(self) -> float | None:
        """Only answered cases: a failure without a response would pull the median to zero."""
        times = [r.usage.milliseconds for r in self.results if r.recognition is not None]
        return median(times) if times else None

    def cost(self, price_input: float, price_output: float) -> float:
        """Dollars for the whole run. Prices are per 1 million tokens."""
        tokens_in = sum(r.usage.input_tokens for r in self.results)
        tokens_out = sum(r.usage.output_tokens for r in self.results)
        return (tokens_in * price_input + tokens_out * price_output) / 1_000_000


_YES_NO = {"yes": True, "no": False}


def load_cases(csv_path: Path) -> list[Case]:
    """Strict on purpose: a typo must stop the run, not silently turn a battery into "no"."""
    cases = []
    with csv_path.open(encoding="utf-8-sig", newline="") as file:
        for line, row in enumerate(csv.DictReader(file, delimiter=";"), start=2):
            if not any((value or "").strip() for value in row.values()):
                continue  # blank line
            try:
                cases.append(_case(row))
            except (ValueError, KeyError, AttributeError) as error:
                raise ValueError(f"{csv_path.name}, Zeile {line}: {error}") from None
    return cases


def _case(row: dict[str, str]) -> Case:
    names = [n.strip() for n in row["names"].split("|") if n.strip()]
    if not names:
        raise ValueError("names ist leer")
    battery = row["has_battery"].strip().casefold()
    if battery not in _YES_NO:
        raise ValueError(f"has_battery muss yes oder no sein, nicht {battery!r}")
    return Case(
        file=row["file"].strip(),
        names=names,
        category=Category(row["category"].strip()),
        has_battery=_YES_NO[battery],
        unclear=_optional_flag(row, "unclear"),
        multiple=_optional_flag(row, "multiple"),
    )


def _optional_flag(row: dict[str, str], column: str) -> bool:
    """A missing column or an empty cell means no; anything but yes or no stops the run."""
    value = (row.get(column) or "").strip().casefold()
    if not value:
        return False
    if value not in _YES_NO:
        raise ValueError(f"{column} muss yes, no oder leer sein, nicht {value!r}")
    return _YES_NO[value]


def evaluate(
    cases: list[Case],
    model_id: str,
    recognize: Callable[[str], tuple[Recognition, Usage]],
    prompt_version: str = "",
) -> Report:
    """One failed case never ends the run: it is recorded with its error and its cost."""
    results = []
    for case in cases:
        try:
            recognition, usage = recognize(case.file)
            results.append(Result(case=case, recognition=recognition, usage=usage))
        except RecognitionFailed as error:
            results.append(Result(case=case, recognition=None, usage=error.usage, error=str(error)))
    return Report(model_id=model_id, prompt_version=prompt_version, results=results)
