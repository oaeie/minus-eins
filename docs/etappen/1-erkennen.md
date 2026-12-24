# Etappe 1: Erkennen

**Fertig, wenn:** 18 von 20 Testfotos richtig erkannt sind und kein Gefahrgut übersehen wurde.
**Themen:** Modellintegration, Converse API, Tool-Schema für feste Antwortform, Testen.

- [x] Foto vorbereiten: drehen, verkleinern, Metadaten entfernen (`image.py`)
- [x] Bedrock aufrufen und Antwort prüfen (`recognize.py`)
- [x] Testset auswerten (`evaluate.py`)
- [x] AWS-Konto, Budget-Alarm und Rechte einrichten (README)
- [x] 20 Fotos machen und beschriften
- [ ] Erste Messung, Ergebnis in die Tabelle im README
- [ ] Fehler sortieren, Prompt oder Kategorien verbessern, neu messen
- [ ] Mit einem größeren Modell vergleichen: Trefferquote, Tokens, Antwortzeit

**Entscheiden und abnehmen**

- [ ] Kategorien: Welche verwechselt das Modell, und welche brauchst du wirklich?
- [x] Zwei Gegenstände auf einem Foto: neues Foto verlangen (Feld `multiple_items`, siehe Entscheidungen)

**Offene Frage:** Warum erzwingt `toolChoice` die Form der Antwort, aber nicht ihre Richtigkeit?
