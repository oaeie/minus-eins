"""The waste guide as documents for the knowledge base and as text for the baseline test.

One document per entry, so chunking never puts two waste types into one chunk. Next to each file
lies a `<file>.metadata.json`: search can filter on its fields later, and the answer can name
source and date. The document text stays in German, because the model reads it.
"""

import csv
import json
import re
from datetime import date
from pathlib import Path

from minus_eins.waste_guide import WasteEntry

_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def file_name(waste_type: str) -> str:
    text = waste_type.casefold().translate(_UMLAUTS)
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def load_entries(path: Path) -> list[WasteEntry]:
    with path.open(encoding="utf-8", newline="") as file:
        return [
            WasteEntry(
                waste_type=row["waste_type"],
                disposal=row["disposal"],
                as_of=date.fromisoformat(row["as_of"]),
            )
            for row in csv.DictReader(file, delimiter=";")
        ]


def write_documents(entries: list[WasteEntry], folder: Path, source: str) -> int:
    """Rewrites the folder. Old files are removed so no outdated rule remains."""
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.txt*"):
        old.unlink()

    used: dict[str, int] = {}
    for entry in entries:
        name = file_name(entry.waste_type)
        used[name] = used.get(name, 0) + 1
        if used[name] > 1:
            name = f"{name}-{used[name]}"
        text = (
            f"Abfallart: {entry.waste_type}\n"
            f"Entsorgungsweg: {entry.disposal}\n"
            f"Quelle: Abfall-ABC Bad Homburg, Stand {entry.as_of.isoformat()}\n"
        )
        (folder / f"{name}.txt").write_text(text, encoding="utf-8")
        metadata = {
            "metadataAttributes": {
                "waste_type": entry.waste_type,
                "disposal": entry.disposal,
                "as_of": entry.as_of.isoformat(),
                "source": source,
            }
        }
        (folder / f"{name}.txt.metadata.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return len(entries)


def as_prompt_text(entries: list[WasteEntry]) -> str:
    """All entries as one list for the baseline test: everything in the prompt, no search."""
    return "\n".join(f"- {e.waste_type}: {e.disposal}" for e in entries)
