---
name: etappe
description: Plant eine Etappe von Minus Eins und arbeitet sie Schritt für Schritt ab
argument-hint: "[1-5]"
disable-model-invocation: true
---

Arbeite an Etappe $ARGUMENTS.

1. Lies `docs/etappen/$ARGUMENTS-*.md` und `docs/entscheidungen.md`. Ohne Nummer: Finde anhand von Code und Häkchen heraus, welche Etappe dran ist.
2. Prüfe, ob „Fertig, wenn“ der vorherigen Etappe erfüllt ist. Wenn nicht: sag es und arbeite an dem, was nicht davon abhängt.
3. Nenne den Stand und den nächsten Schritt in höchstens 5 Zeilen, dann leg los. Warte nur bei Kosten (AWS) oder schwer Umkehrbarem auf das Okay.
4. Arbeite nur diesen einen Schritt ab: erst Test, dann Code, dann `uv run pytest`.
5. Bei „Entscheiden und abnehmen“: zwei bis drei Optionen mit Empfehlung zeigen oder den fertigen Code kurz erklären. Erst nach dem Okay abhaken.
6. Hake den Schritt in der Etappendatei ab. Entscheidungen mit echter Alternative kommen als eine Zeile in `docs/entscheidungen.md`.
7. Sag in ein bis zwei Sätzen, was sich geändert hat und was als Nächstes kommt.
