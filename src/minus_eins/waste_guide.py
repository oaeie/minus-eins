"""Fetch the city's waste guide ("Abfall-ABC") once and store it as CSV.

The page shows each entry as a block with two columns: the waste type on the left, the disposal
route on the right. The page has no date, so the date of the download counts as `as_of`.
The page content is plain text: it is stored, never read as an instruction.
"""

import csv
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path

from pydantic import BaseModel

SOURCE = "https://www.bad-homburg.de/de/stadt/betriebshof/abfallmanagement/abfall-abc"
# Rules change, e.g. collection dates and accepted items. Older data is not used.
MAX_AGE = timedelta(days=365)
COLUMNS: list[str] = ["waste_type", "disposal", "as_of"]


class WasteEntry(BaseModel):
    """One entry of the waste guide. The texts stay in German, as published by the city."""

    waste_type: str
    disposal: str
    as_of: date


class _Parser(HTMLParser):
    """Collects the text of the `wysiwyg` columns inside every `md:grid-cols-2` block."""

    def __init__(self) -> None:
        super().__init__()
        self.blocks: list[list[str]] = []
        self._depth = 0  # nested <div> while inside a block
        self._column_start: int | None = None  # depth at which the current column began
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("p", "br"):  # paragraphs and line breaks separate words
            self._text.append(" ")
        if tag != "div":
            return
        classes = (dict(attrs).get("class") or "").split()
        if self._depth == 0:
            if "md:grid-cols-2" in classes:
                self._depth = 1
                self.blocks.append([])
            return
        self._depth += 1
        if "wysiwyg" in classes and self._column_start is None:
            self._column_start = self._depth
            self._text = []

    def handle_endtag(self, tag: str) -> None:
        if tag != "div" or self._depth == 0:
            return
        if self._column_start == self._depth:
            self.blocks[-1].append(" ".join("".join(self._text).split()))
            self._column_start = None
        self._depth -= 1

    def handle_data(self, data: str) -> None:
        if self._column_start is not None:
            self._text.append(data)


def parse_entries(html: str, as_of: date) -> list[WasteEntry]:
    parser = _Parser()
    parser.feed(html)
    return [
        WasteEntry(waste_type=block[0], disposal=block[1], as_of=as_of)
        for block in parser.blocks
        if len(block) == 2 and block[0] and block[1]
    ]


# The page is a few hundred KB. More, or a redirect elsewhere, is not the page we know.
MAX_BYTES = 5_000_000
ALLOWED_PREFIX = "https://www.bad-homburg.de/"


def _download(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "minus-eins-demo"})
    with urllib.request.urlopen(request, timeout=30) as response:
        final_url = response.geturl()
        if not final_url.startswith(ALLOWED_PREFIX):
            raise ValueError(f"Umleitung auf eine fremde Adresse: {final_url}")
        body = response.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("Seite größer als erwartet, Abbruch.")
    return body.decode("utf-8")


def fetch(url: str, as_of: date, download: Callable[[str], str] = _download) -> list[WasteEntry]:
    return parse_entries(download(url), as_of)


def ensure_current(entries: list[WasteEntry], today: date) -> None:
    """Refuses a waste guide older than MAX_AGE: better no answer than an outdated rule."""
    if not entries:
        raise ValueError("Abfall-ABC ist leer.")
    oldest = min(entry.as_of for entry in entries)
    if today - oldest > MAX_AGE:
        raise ValueError(
            f"Abfall-ABC ist älter als 12 Monate (Stand {oldest.isoformat()}). "
            "Bitte mit `minus-eins fetch-waste-guide` neu laden."
        )


def load_csv(path: Path) -> list[WasteEntry]:
    with path.open(encoding="utf-8", newline="") as file:
        return [
            WasteEntry(
                waste_type=row["waste_type"],
                disposal=row["disposal"],
                as_of=date.fromisoformat(row["as_of"]),
            )
            for row in csv.DictReader(file, delimiter=";")
        ]


def load_guide(path: Path, today: date) -> dict[str, WasteEntry]:
    """The one way to get the guide for `check`: refuses outdated or ambiguous data."""
    entries = load_csv(path)
    ensure_current(entries, today)
    return lookup(entries)


def lookup(entries: list[WasteEntry]) -> dict[str, WasteEntry]:
    """Entries by waste type, for `check`. Duplicates would make a citation ambiguous."""
    result: dict[str, WasteEntry] = {}
    for entry in entries:
        if entry.waste_type in result:
            raise ValueError(f"Abfallart doppelt im Abfall-ABC: {entry.waste_type}")
        result[entry.waste_type] = entry
    return result


def write_csv(entries: list[WasteEntry], target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS, delimiter=";")
        writer.writeheader()
        for entry in entries:
            writer.writerow(entry.model_dump(mode="json"))


@dataclass
class GuideChanges:
    """What a reload changes against the last stored guide. Shown before anything is replaced."""

    old_count: int
    new_count: int
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    changed: list[tuple[str, str, str]] = field(default_factory=list)  # type, old, new

    @property
    def is_empty(self) -> bool:
        return not (self.added or self.removed or self.changed)

    def summary(self) -> str:
        lines = [f"Abfall-ABC: {self.old_count} → {self.new_count} Einträge"]
        if self.removed:
            lines.append(f"Entfernt ({len(self.removed)}): {', '.join(self.removed)}")
        if self.added:
            lines.append(f"Neu ({len(self.added)}): {', '.join(self.added)}")
        for waste_type, old, new in self.changed:
            lines.append(f"Geändert: {waste_type}: „{old}“ → „{new}“")
        if self.is_empty:
            lines.append("Keine inhaltlichen Änderungen.")
        return "\n".join(lines)


def _same_text(a: str, b: str) -> bool:
    return a.split() == b.split()


def compare(old: list[WasteEntry], new: list[WasteEntry]) -> GuideChanges:
    """Compares by waste type. The date is left out: it changes with every download."""
    before = {e.waste_type: e.disposal for e in old}
    after = {e.waste_type: e.disposal for e in new}
    return GuideChanges(
        old_count=len(old),
        new_count=len(new),
        added=sorted(after.keys() - before.keys()),
        removed=sorted(before.keys() - after.keys()),
        changed=[
            (t, before[t], after[t])
            for t in sorted(before.keys() & after.keys())
            if not _same_text(before[t], after[t])
        ],
    )
