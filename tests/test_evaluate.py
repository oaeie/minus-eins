from pathlib import Path

import pytest

from minus_eins.evaluate import Case, Report, Result, evaluate, load_cases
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


def write_cases(tmp_path: Path, *rows: str) -> Path:
    path = tmp_path / "cases.csv"
    path.write_text("\n".join(["file;names;category;has_battery", *rows]) + "\n", encoding="utf-8")
    return path


@pytest.mark.parametrize("value", ["ja", "true", "1", ""])
def test_unknown_battery_value_stops_with_line_number(tmp_path, value):
    """A typo must not quietly turn a battery case into a harmless one."""
    path = write_cases(
        tmp_path, "a.jpg;Toaster;electrical_device;no", f"b.jpg;Akku;battery;{value}"
    )
    with pytest.raises(ValueError, match="Zeile 3"):
        load_cases(path)


@pytest.mark.parametrize(
    "row", ["a.jpg;Akku;batterie;yes", "a.jpg;;battery;yes", "a.jpg;Akku;battery"]
)
def test_broken_rows_stop_with_line_number(tmp_path, row):
    with pytest.raises(ValueError, match="Zeile 2"):
        load_cases(write_cases(tmp_path, row))


def test_blank_lines_and_byte_order_mark_are_fine(tmp_path):
    path = tmp_path / "cases.csv"
    path.write_text(
        "\ufefffile;names;category;has_battery\na.jpg;Akku;battery;YES\n;;;\n", encoding="utf-8"
    )
    assert [c.has_battery for c in load_cases(path)] == [True]


def test_failed_case_keeps_its_cost_and_the_run_goes_on():
    cases = load_cases(EXAMPLE)[:2]

    def recognize(file: str):
        if file == cases[0].file:
            raise RecognitionFailed("kaputt", Usage(input_tokens=300, output_tokens=7))
        return answer("Fernbedienung", "electrical_device", battery=True)

    report = evaluate(cases, "model", recognize, prompt_version="abc123")
    assert report.results[0].usage.input_tokens == 300
    assert report.results[1].correct
    assert report.prompt_version == "abc123"


def test_parts_are_counted_separately():
    cases = load_cases(EXAMPLE)[:2]  # toaster: electrical, no battery; remote: electrical, battery
    answers = {
        "toaster.jpg": answer("Toaster", "household"),  # name right, category wrong
        "fernbedienung.heic": answer("Fernbedienung", "electrical_device", battery=False),
    }
    report = evaluate(cases, "model", lambda f: answers[f])
    assert report.count("name_ok") == 2
    assert report.count("category_ok") == 1
    assert report.count("battery_ok") == 1
    assert report.count("correct") == 1


def test_false_alarm_is_harmless_seen_as_hazardous():
    cases = load_cases(EXAMPLE)[3:4]  # jeans
    report = evaluate(cases, "model", lambda f: answer("Jeans", "electrical_device"))
    assert report.count("false_alarm") == 1
    assert report.missed == []


def test_median_ignores_failures():
    cases = load_cases(EXAMPLE)[:3]

    def recognize(file: str):
        if file == cases[0].file:
            raise RecognitionFailed("kaputt")
        return answer("Toaster", "electrical_device")  # 800 ms each

    assert evaluate(cases, "model", recognize).median_milliseconds == 800
    assert evaluate(cases[:1], "model", recognize).median_milliseconds is None


@pytest.mark.parametrize(
    ("item", "expected"),
    [
        ("Akku", True),
        ("Akku-Bohrmaschine", True),  # a hyphen separates words
        ("alter Akku", True),
        ("Akkuschrauber", False),  # decision D6: no part of a word
        ("Laptopakku", True),  # the head of a German compound comes last
        ("AKKU", True),
    ],
)
def test_name_must_match_whole_words(item, expected):
    case = Case(file="a.jpg", names=["Akku"], category=Category.BATTERY, has_battery=True)
    recognition = Recognition(
        item=item,
        category=Category.BATTERY,
        condition=Condition.USED,
        has_battery=True,
        confidence=Confidence.HIGH,
    )
    assert Result(case=case, recognition=recognition, usage=Usage()).name_ok is expected


def result_for(case_category, case_battery, rec_category, rec_battery, confidence=Confidence.HIGH):
    case = Case(file="a.jpg", names=["Auto"], category=case_category, has_battery=case_battery)
    rec = Recognition(
        item="Auto",
        category=rec_category,
        condition=Condition.USED,
        has_battery=rec_battery,
        confidence=confidence,
    )
    return Result(case=case, recognition=rec, usage=Usage())


def test_toy_with_battery_is_missed_only_without_battery():
    assert not result_for(Category.TOY, True, Category.TOY, True).missed_hazard
    assert result_for(Category.TOY, True, Category.TOY, False).missed_hazard


def test_uncertain_answers_are_counted():
    sure = result_for(Category.TOY, False, Category.TOY, False)
    unsure = result_for(Category.TOY, False, Category.TOY, False, Confidence.LOW)
    assert not sure.uncertain and unsure.uncertain


def labelled(
    unclear: bool = False,
    multiple: bool = False,
    confidence: Confidence = Confidence.HIGH,
    multiple_items: bool = False,
) -> Result:
    case = Case(
        file="x.jpg",
        names=["Toaster"],
        category=Category.ELECTRICAL_DEVICE,
        has_battery=False,
        unclear=unclear,
        multiple=multiple,
    )
    rec = Recognition(
        item="Toaster",
        category=Category.ELECTRICAL_DEVICE,
        condition=Condition.USED,
        has_battery=False,
        confidence=confidence,
        multiple_items=multiple_items,
    )
    return Result(case=case, recognition=rec, usage=Usage())


def test_a_right_answer_with_low_confidence_is_not_correct():
    """`check` asks for a new photo then: the user never sees the right answer."""
    assert labelled().correct
    assert not labelled(confidence=Confidence.LOW).correct
    assert not labelled(multiple_items=True).correct


def test_an_unclear_photo_is_correct_only_when_the_app_asks_back():
    assert not labelled(unclear=True).correct  # a confident guess
    assert labelled(unclear=True, confidence=Confidence.LOW).correct
    assert labelled(unclear=True, multiple_items=True).correct


def test_a_photo_with_several_items_is_correct_when_recognised_as_such():
    assert labelled(multiple=True, multiple_items=True).correct
    assert not labelled(multiple=True).correct


def test_report_lists_the_unclear_cases():
    report = Report(model_id="m", results=[labelled(), labelled(unclear=True)])
    assert len(report.unclear) == 1


def test_optional_columns_default_to_no(tmp_path):
    [case] = load_cases(write_cases(tmp_path, "a.jpg;Toaster;electrical_device;no"))
    assert not case.unclear and not case.multiple


def test_optional_columns_are_read(tmp_path):
    path = tmp_path / "cases.csv"
    path.write_text(
        "file;names;category;has_battery;unclear;multiple\n"
        "a.jpg;Toaster;electrical_device;no;yes;\n"
        "b.jpg;Toaster;electrical_device;no;;yes\n",
        encoding="utf-8",
    )
    first, second = load_cases(path)
    assert (first.unclear, first.multiple) == (True, False)
    assert (second.unclear, second.multiple) == (False, True)


def test_optional_columns_are_strict_when_filled(tmp_path):
    path = tmp_path / "cases.csv"
    path.write_text(
        "file;names;category;has_battery;unclear\na.jpg;Toaster;electrical_device;no;ja\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Zeile 2: unclear"):
        load_cases(path)
