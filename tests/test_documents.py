import json
from datetime import date

from minus_eins.documents import as_prompt_text, file_name, load_entries, write_documents
from minus_eins.waste_guide import WasteEntry, write_csv

AS_OF = date(2026, 12, 23)
ENTRIES = [
    WasteEntry(waste_type="Testabfall, groß & klein", disposal="Wertstoffhof", as_of=AS_OF),
    WasteEntry(waste_type="Öl/Fett", disposal="Schadstoffsammlung", as_of=AS_OF),
    WasteEntry(waste_type="Öl Fett", disposal="Restmülltonne", as_of=AS_OF),
]


def test_file_name_without_special_characters():
    assert file_name("Testabfall, groß & klein") == "testabfall-gross-klein"
    assert file_name("Öl/Fett") == "oel-fett"


def test_csv_round_trip(tmp_path):
    path = tmp_path / "waste-guide.csv"
    write_csv(ENTRIES, path)
    assert load_entries(path) == ENTRIES


def test_one_document_and_metadata_per_entry(tmp_path):
    count = write_documents(ENTRIES, tmp_path, source="https://beispiel.invalid/abc")
    assert count == 3
    text = (tmp_path / "testabfall-gross-klein.txt").read_text(encoding="utf-8")
    assert "Testabfall, groß & klein" in text
    assert "Wertstoffhof" in text
    metadata = json.loads(
        (tmp_path / "testabfall-gross-klein.txt.metadata.json").read_text(encoding="utf-8")
    )
    assert metadata == {
        "metadataAttributes": {
            "waste_type": "Testabfall, groß & klein",
            "as_of": "2026-12-23",
            "source": "https://beispiel.invalid/abc",
        }
    }


def test_duplicate_file_names_are_numbered(tmp_path):
    write_documents(ENTRIES, tmp_path, source="q")
    assert (tmp_path / "oel-fett.txt").exists()
    assert (tmp_path / "oel-fett-2.txt").exists()


def test_old_documents_are_replaced(tmp_path):
    (tmp_path / "outdated.txt").write_text("alt", encoding="utf-8")
    (tmp_path / "outdated.txt.metadata.json").write_text("{}", encoding="utf-8")
    write_documents(ENTRIES[:1], tmp_path, source="q")
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "testabfall-gross-klein.txt",
        "testabfall-gross-klein.txt.metadata.json",
    ]


def test_prompt_text_lists_every_entry_as_one_line():
    text = as_prompt_text(ENTRIES)
    assert text.splitlines() == [
        "- Testabfall, groß & klein: Wertstoffhof",
        "- Öl/Fett: Schadstoffsammlung",
        "- Öl Fett: Restmülltonne",
    ]


def test_metadata_fits_the_s3_vectors_limit(tmp_path):
    """S3 Vectors keeps at most 1 KB of own metadata per vector; more fails the ingestion."""
    longest = WasteEntry(
        waste_type="Elektrogroßgeräte (Kühl- und Wärmegeräte nur Metallabfuhr oder Abgabe "
        "Deponie Brandholz!) " * 2,
        disposal="x" * 2000,
        as_of=date(2026, 12, 23),
    )
    write_documents([longest], tmp_path, source="https://www.bad-homburg.de/" + "a" * 80)
    (meta,) = tmp_path.glob("*.metadata.json")
    compact = json.dumps(json.loads(meta.read_text(encoding="utf-8")), ensure_ascii=False)
    assert len(compact.encode("utf-8")) < 1024


def test_text_holds_no_repeated_source_line(tmp_path):
    write_documents(ENTRIES, tmp_path, source="https://beispiel.invalid/abc")
    text = (tmp_path / "testabfall-gross-klein.txt").read_text(encoding="utf-8")
    assert "Quelle" not in text and "Stand" not in text
