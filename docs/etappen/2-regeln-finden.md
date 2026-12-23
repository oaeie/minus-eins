# Etappe 2: Regeln finden (RAG)

**Fertig, wenn:** die richtige Regel in 18 von 20 Fällen unter den ersten 5 Treffern ist.
**Themen:** Embeddings, Chunking, Vektorspeicher, Knowledge Bases, Metadaten.

- [ ] Erlaubnis der Abfallberatung zum Speichern einholen
- [ ] Abfall-ABC einmal laden und als `daten/abfall-abc.csv` ablegen (Abfallart, Entsorgungsweg, Stand). `daten/` bleibt aus Git heraus, bis die Stadt der Veröffentlichung zustimmt
- [ ] 20 Suchfälle als Testset anlegen
- [ ] Je Eintrag ein kleines Dokument erzeugen, damit nichts vermischt wird
- [ ] Pulumi-Projekt anlegen: S3-Bucket, S3 Vectors, Knowledge Base, IAM-Rolle
- [ ] `regeln_suchen(text)` mit der Retrieve API, Rückgabe mit Textstelle und Quelle
- [ ] Messung: Trefferquote unter den ersten 5
- [ ] **Gegentest:** alle Einträge direkt in den Prompt. Qualität, Tokens und Antwortzeit vergleichen
- [ ] Ergebnis in `docs/entscheidungen.md`

**Entscheiden und abnehmen**

- [ ] Knowledge Base oder alles in den Prompt? Mit den Messwerten begründen
- [ ] 20 Suchfälle prüfen, z. B. „Toaster“ → „Elektrokleingeräte“. Der Toaster steht selbst nicht im Abfall-ABC

**Offene Frage:** Ab welcher Dokumentmenge gewinnt RAG gegen den langen Prompt, und was ändert Prompt Caching daran?
