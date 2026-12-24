from pathlib import Path

import pytest

from minus_eins.search_eval import SearchCase, evaluate_search, load_search_cases

EXAMPLE = Path(__file__).parent.parent / "testset" / "search-cases-example.csv"


def hits(*waste_types: str) -> list[str]:
    return list(waste_types)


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
