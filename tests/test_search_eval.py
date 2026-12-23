from pathlib import Path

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
