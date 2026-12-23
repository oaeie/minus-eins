import csv
from datetime import date

from minus_eins.waste_guide import WasteEntry, fetch, parse_entries, write_csv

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
