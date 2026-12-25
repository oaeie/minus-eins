from pathlib import Path

import pytest

from minus_eins.search_eval import (
    Hit,
    SearchCase,
    evaluate_search,
    load_search_cases,
    thresholds,
)

EXAMPLE = Path(__file__).parent.parent / "testset" / "search-cases-example.csv"


def hits(*waste_types: str) -> list[Hit]:
    """Hits in the given order, scores falling from 1.0."""
    return [Hit(waste_type=t, score=1.0 - i / 10) for i, t in enumerate(waste_types)]


def test_example_file_is_readable():
    cases = load_search_cases(EXAMPLE)
    assert cases[0] == SearchCase(query="Toaster", expected=["Elektrokleingeräte"])
    assert len(cases[1].expected) == 2


def test_hit_among_first_five():
    cases = [
        SearchCase(query="a", expected=["Ziel"]),
        SearchCase(query="b", expected=["Ziel"]),
        SearchCase(query="c", expected=["Ziel"]),
    ]
    answers = {
        "a": hits("Ziel"),
        "b": hits("1", "2", "3", "4", "Ziel"),
        "c": hits("1", "2", "3", "4", "5", "Ziel"),  # rank 6 does not count
    }
    report = evaluate_search(cases, lambda query: answers[query])
    assert [r.rank for r in report.results] == [1, 5, None]
    assert report.correct == 2
    assert round(report.hit_rate, 2) == 0.67


def test_comparison_ignores_case():
    report = evaluate_search(
        [SearchCase(query="x", expected=["Elektrokleingeräte"])],
        lambda _: hits("elektrokleingeräte"),
    )
    assert report.correct == 1


def test_one_of_several_expected_is_enough():
    report = evaluate_search(
        [SearchCase(query="x", expected=["A", "B"])],
        lambda _: hits("B"),
    )
    assert report.results[0].rank == 1


def test_mrr_rewards_the_first_place():
    cases = [SearchCase(query=q, expected=["Ziel"]) for q in "abc"]
    answers = {"a": hits("Ziel"), "b": hits("1", "Ziel"), "c": hits("1", "2", "3", "4", "5")}
    report = evaluate_search(cases, lambda query: answers[query])
    assert round(report.mrr, 2) == round((1 + 1 / 2 + 0) / 3, 2)


@pytest.mark.parametrize("k", [0, -1])
def test_k_below_one_is_refused(k):
    with pytest.raises(ValueError, match="k muss"):
        evaluate_search([SearchCase(query="x", expected=["A"])], lambda _: hits("A"), k=k)


def test_row_without_expected_stops_with_line_number(tmp_path):
    path = tmp_path / "s.csv"
    path.write_text("query;expected\nToaster;Elektrokleingeräte\nKühlschrank;\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Zeile 3"):
        load_search_cases(path)


def test_empty_report_is_zero_not_an_error():
    report = evaluate_search([], lambda _: [])
    assert (report.hit_rate, report.mrr) == (0.0, 0.0)


def test_dash_marks_a_negative_case(tmp_path):
    path = tmp_path / "s.csv"
    path.write_text("query;expected\nUran;-\n", encoding="utf-8")
    assert load_search_cases(path)[0].negative


def test_negative_case_is_right_only_when_no_hit_reaches_the_threshold():
    cases = [SearchCase(query="Uran", expected=[])]
    weak = [Hit(waste_type="Bauschutt", score=0.3)]
    assert evaluate_search(cases, lambda _: weak, min_score=0.5).rejected_negatives == 1
    assert evaluate_search(cases, lambda _: weak, min_score=0.2).rejected_negatives == 0


def test_negative_cases_do_not_count_into_the_hit_rate():
    cases = [SearchCase(query="a", expected=["Ziel"]), SearchCase(query="Uran", expected=[])]
    report = evaluate_search(cases, lambda q: hits("Ziel") if q == "a" else [])
    assert (report.hit_rate, report.mrr, report.rejected_negatives) == (1.0, 1.0, 1)


def test_hit_below_threshold_does_not_count():
    cases = [SearchCase(query="a", expected=["Ziel"])]
    found = [Hit(waste_type="Ziel", score=0.4)]
    assert evaluate_search(cases, lambda _: found, min_score=0.5).correct == 0


def test_search_order_does_not_matter_only_the_score():
    cases = [SearchCase(query="a", expected=["Ziel"])]
    found = [Hit(waste_type="Andere", score=0.2), Hit(waste_type="Ziel", score=0.9)]
    assert evaluate_search(cases, lambda _: found).results[0].rank == 1


def test_one_search_serves_every_threshold():
    calls: list[str] = []
    cases = [SearchCase(query="a", expected=["Ziel"]), SearchCase(query="Uran", expected=[])]
    answers = {"a": [Hit(waste_type="Ziel", score=0.6)], "Uran": [Hit(waste_type="X", score=0.4)]}

    def search(query: str) -> list[Hit]:
        calls.append(query)
        return answers[query]

    table = thresholds(evaluate_search(cases, search), [0.7, 0.0, 0.5])
    assert len(calls) == 2
    assert [(r.min_score, r.correct, r.rejected_negatives) for r in table] == [
        (0.0, 1, 0),
        (0.5, 1, 1),
        (0.7, 0, 1),
    ]
