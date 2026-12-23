from pathlib import Path

import pytest

from minus_eins.evaluate import evaluate, load_cases
from minus_eins.models import Category, Condition, Confidence, Recognition, Usage
from minus_eins.recognize import RecognitionFailed

EXAMPLE = Path(__file__).parent.parent / "testset" / "example.csv"


def answer(item: str, category: str, battery: bool = False) -> tuple[Recognition, Usage]:
    recognition = Recognition(
        item=item,
        category=Category(category),
        condition=Condition.USED,
        has_battery=battery,
        confidence=Confidence.HIGH,
    )
    return recognition, Usage(input_tokens=1000, output_tokens=100, milliseconds=800)


def test_example_file_is_readable():
    cases = load_cases(EXAMPLE)
    assert len(cases) == 5
    assert cases[2].names == ["Knopfzelle", "Batterie"]
    assert cases[2].is_hazardous


def test_report_counts_hits_errors_and_hazards():
    answers = {
        "toaster.jpg": answer("Alter Toaster", "electrical_device"),
        "fernbedienung.heic": answer("Fernbedienung", "household"),  # missed hazard
        "knopfzelle.jpg": answer("Batterie", "battery", battery=True),
        "jeans.jpg": answer("Decke", "textile"),  # wrong name, but harmless
    }

    def recognize(file: str):
        if file not in answers:
            raise RecognitionFailed("keine Antwort")
        return answers[file]

    report = evaluate(load_cases(EXAMPLE), "model", recognize)

    assert report.correct == 2
    assert [r.case.file for r in report.missed] == ["fernbedienung.heic"]
    assert report.results[4].error == "keine Antwort"
    assert report.cost(price_input=1.0, price_output=10.0) == pytest.approx(0.008)
