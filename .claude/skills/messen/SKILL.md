---
name: messen
description: Lässt das Testset laufen, vergleicht mit dem letzten Lauf und sortiert die Fehler
disable-model-invocation: true
---

1. Sag, wie viele Bedrock-Aufrufe der Lauf auslöst (ein Aufruf pro Zeile in `testset/faelle.csv`, bei ungültiger Antwort zwei).
2. Führe `uv run minus-eins messen` aus.
3. Vergleiche die zwei neuesten Dateien in `ergebnisse/`: Trefferquote, übersehenes Gefahrgut, Tokens, Antwortzeit.
4. Sortiere die Fehler nach Ursache: Foto schlecht, Kategorie unklar definiert, Modell liegt falsch, Testfall falsch beschriftet.
5. Schlag genau eine Änderung vor, die am meisten bringt. Noch nicht umsetzen.

Übersehenes Gefahrgut steht immer zuerst, auch wenn die Trefferquote gut ist.
Bei 20 Fällen ist ein Unterschied von einem Treffer Zufall. Sag das dazu.
