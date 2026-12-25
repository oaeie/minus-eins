import csv
from datetime import date

import pytest

from minus_eins.waste_guide import (
    WasteEntry,
    compare,
    ensure_current,
    fetch,
    parse_entries,
    write_csv,
)

# Made-up entries in the structure of the real page. No content of the city in the repo.
PAGE = """
<html><body>
<nav><ul><li>Menü</li></ul></nav>
<div class="text-columns"><div class="w-full">
  <div class="mb-7-em"><div class="gd-title"><h2 class="block font-bold h2"></h2></div></div>
  <div class="grid md:grid-cols-2 gap-4-em">
    <div class="wysiwyg"><p>Testabfall, auch klein</p> </div>
    <div class="wysiwyg"><p>Wertstoffhof,<br>Fachhandel</p></div>
  </div>
</div></div>
<div class="text-columns"><div class="w-full">
  <div class="grid md:grid-cols-2 gap-4-em">
    <div class="wysiwyg"><p>Zweiter   Abfall</p><p>mit Zusatz</p></div>
    <div class="wysiwyg"><p>Restmülltonne</p></div>
  </div>
</div></div>
<div class="grid md:grid-cols-2 gap-4-em"><div class="wysiwyg"><p>Ohne Weg</p></div></div>
</body></html>
"""

AS_OF = date(2026, 12, 23)


def test_reads_waste_type_and_disposal():
    entries = parse_entries(PAGE, AS_OF)
    assert entries == [
        WasteEntry(
            waste_type="Testabfall, auch klein",
            disposal="Wertstoffhof, Fachhandel",
            as_of=AS_OF,
        ),
        WasteEntry(waste_type="Zweiter Abfall mit Zusatz", disposal="Restmülltonne", as_of=AS_OF),
    ]


def test_skips_blocks_without_two_columns():
    waste_types = [e.waste_type for e in parse_entries(PAGE, AS_OF)]
    assert "Ohne Weg" not in waste_types


def test_fetch_uses_given_download_function():
    calls: list[str] = []

    def download(url: str) -> str:
        calls.append(url)
        return PAGE

    entries = fetch("https://beispiel.invalid/abc", AS_OF, download)
    assert calls == ["https://beispiel.invalid/abc"]
    assert len(entries) == 2


def test_csv_with_semicolon(tmp_path):
    target = tmp_path / "data" / "waste-guide.csv"
    write_csv(parse_entries(PAGE, AS_OF), target)
    with target.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file, delimiter=";"))
    assert rows[0] == {
        "waste_type": "Testabfall, auch klein",
        "disposal": "Wertstoffhof, Fachhandel",
        "as_of": "2026-12-23",
    }


def test_guide_younger_than_a_year_is_used():
    entries = [WasteEntry(waste_type="Laub", disposal="Biotonne", as_of=date(2026, 1, 1))]
    ensure_current(entries, today=date(2026, 12, 31))


def test_guide_older_than_a_year_is_refused():
    """Decision D9: better no answer than an outdated rule."""
    entries = [
        WasteEntry(waste_type="Laub", disposal="Biotonne", as_of=date(2026, 12, 1)),
        WasteEntry(waste_type="Akku", disposal="Wertstoffhof", as_of=date(2025, 12, 1)),
    ]
    with pytest.raises(ValueError, match="älter als 12 Monate"):
        ensure_current(entries, today=date(2026, 12, 24))


def test_empty_guide_is_refused():
    with pytest.raises(ValueError, match="leer"):
        ensure_current([], today=date(2026, 12, 24))


class FakeResponse:
    def __init__(self, url: str, body: bytes) -> None:
        self.url, self.body = url, body

    def geturl(self) -> str:
        return self.url

    def read(self, limit: int) -> bytes:
        return self.body[:limit]

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        return None


def serve(monkeypatch, url: str, body: bytes) -> None:
    from minus_eins import waste_guide

    monkeypatch.setattr(
        waste_guide.urllib.request, "urlopen", lambda *a, **k: FakeResponse(url, body)
    )


def test_download_refuses_a_redirect_elsewhere(monkeypatch):
    from minus_eins.waste_guide import _download

    serve(monkeypatch, "https://evil.invalid/abc", b"<html></html>")
    with pytest.raises(ValueError, match="fremde Adresse"):
        _download("https://www.bad-homburg.de/x")


def test_download_refuses_an_oversized_page(monkeypatch):
    from minus_eins.waste_guide import MAX_BYTES, _download

    serve(monkeypatch, "https://www.bad-homburg.de/x", b"a" * (MAX_BYTES + 1))
    with pytest.raises(ValueError, match="größer"):
        _download("https://www.bad-homburg.de/x")


def test_download_returns_the_page(monkeypatch):
    from minus_eins.waste_guide import _download

    serve(monkeypatch, "https://www.bad-homburg.de/x", "Bücher".encode())
    assert _download("https://www.bad-homburg.de/x") == "Bücher"


def test_load_guide_refuses_old_data(tmp_path):
    from minus_eins.waste_guide import load_guide

    path = tmp_path / "waste-guide.csv"
    write_csv([WasteEntry(waste_type="Laub", disposal="Biotonne", as_of=date(2025, 1, 1))], path)
    with pytest.raises(ValueError, match="älter"):
        load_guide(path, today=date(2026, 12, 24))
    assert set(load_guide(path, today=date(2025, 6, 1))) == {"Laub"}


# --- Reloading: no rule may disappear unnoticed ------------------------------------------------


def entry(waste_type: str, disposal: str, as_of: date = AS_OF) -> WasteEntry:
    return WasteEntry(waste_type=waste_type, disposal=disposal, as_of=as_of)


def test_compare_finds_added_removed_and_changed():
    old = [entry("Laub", "Biotonne"), entry("Akku", "Wertstoffhof"), entry("Glas", "Container")]
    new = [entry("Laub", "Biotonne"), entry("Akku", "Wertstoffhof, Handel"), entry("Neu", "X")]
    changes = compare(old, new)
    assert changes.added == ["Neu"]
    assert changes.removed == ["Glas"]
    assert changes.changed == [("Akku", "Wertstoffhof", "Wertstoffhof, Handel")]
    assert (changes.old_count, changes.new_count) == (3, 3)


def test_a_new_date_alone_is_no_change():
    old = [entry("Laub", "Biotonne", date(2026, 1, 1))]
    new = [entry("Laub", "Biotonne", date(2026, 12, 1))]
    assert compare(old, new).is_empty


def test_only_whitespace_in_the_text_is_no_change():
    assert compare([entry("Laub", "Bio  tonne")], [entry("Laub", "Bio tonne")]).is_empty


def test_summary_names_every_removed_rule():
    changes = compare([entry("Akku", "Wertstoffhof"), entry("Laub", "Biotonne")], [])
    text = changes.summary()
    assert "2 → 0 Einträge" in text
    assert "Entfernt (2): Akku, Laub" in text
