# Etappe 2: Regeln finden (RAG)

**Fertig, wenn:** die richtige Regel in 18 von 20 Fällen unter den ersten 5 Treffern ist.
**Themen:** Embeddings, Chunking, Vektorspeicher, Knowledge Bases, Metadaten.

- [x] Abfall-ABC einmal laden und als `data/waste-guide.csv` ablegen (Abfallart, Entsorgungsweg, Stand). `data/` bleibt aus Git heraus
- [x] 20 Suchfälle als Testset anlegen
- [x] Je Eintrag ein kleines Dokument erzeugen, damit nichts vermischt wird
- [ ] Pulumi-Projekt anlegen: S3-Bucket, S3 Vectors, Knowledge Base, IAM-Rolle. Im Vektorindex `AMAZON_BEDROCK_TEXT` als nicht filterbar anlegen (lässt sich später nicht ändern), Chunking „keine Aufteilung“, weil jedes Dokument ein Eintrag ist
- [ ] `find_rules(text)` mit der Retrieve API, Rückgabe mit Abfallart, Score und Quelle
- [ ] Messung: Trefferquote unter den ersten 5 und MRR (`search_eval.py`)
- [ ] Negativfälle: Anfragen ohne passende Regel. Score-Schwelle festlegen, unter der es einen Verweis gibt
- [x] Beim Neuladen des Abfall-ABC: Anzahl und Änderungen gegen den letzten Stand anzeigen, damit keine Regel still verschwindet
- [ ] **Gegentest:** alle Einträge direkt in den Prompt. Qualität, Tokens und Antwortzeit vergleichen
- [ ] Ergebnis in `docs/entscheidungen.md`

**Entscheiden und abnehmen**

- [ ] Knowledge Base oder alles in den Prompt? Mit den Messwerten begründen
- [ ] 20 Suchfälle prüfen, z. B. „Toaster“ → „Elektrokleingeräte“. Der Toaster steht selbst nicht im Abfall-ABC

**Ohne AWS vorbereitet:** Pulumi-Programm (`infra/stack.py`), `find_rules` (`rules.py`), Messung mit Negativfällen (`-` in `expected`) und Tabelle der Schwellen (`minus-eins evaluate-search`). Offen ist der Lauf gegen die Knowledge Base.

**Offene Frage:** Ab welcher Dokumentmenge gewinnt RAG gegen den langen Prompt, und was ändert Prompt Caching daran?
