# Entscheidungen

Eine Zeile pro Entscheidung mit echter Alternative.

| Datum | Entscheidung | Verworfen | Grund |
| --- | --- | --- | --- |
| 2026-12-22 | feste Schritte, nur der Vorschlag ist ein Agent | alles als freier Agent | leichter zu testen, günstiger |
| 2026-12-22 | Strands Agents in Lambda | AgentCore Runtime | weniger Teile zum Start, AgentCore folgt in Etappe 5 |
| 2026-12-22 | S3 Vectors | OpenSearch | keine Infrastruktur zu betreiben |
| 2026-12-22 | Retrieve, dann Converse | RetrieveAndGenerate | Nova 2 Lite wird dort nicht unterstützt |
| 2026-12-22 | Tool-Schema, geprüft mit Pydantic | Structured Outputs | Nova 2 Lite unterstützt sie auf Bedrock nicht |
| 2026-12-22 | React im Browser | native iOS-App | Schwerpunkt der Demo ist die KI |
| 2026-12-23 | Etappe 2 beginnt vor Abschluss von Etappe 1 | warten | Etappe 1 wartet auf die Freischaltung von Bedrock |
| 2026-12-23 | Abfall-ABC nur lokal in `data/` | im Repo veröffentlichen | Inhalte gehören der Stadt |
| 2026-12-23 | App mit Vite, React und TypeScript, Typen aus dem Pydantic-Schema erzeugt | Next.js; Typen von Hand | rein statisch auf S3 und CloudFront, Vertrag bricht laut statt still |
| 2026-12-23 | `check.py` prüft das Zitat gegen das Abfall-ABC, der Weg muss aus dem Text der Stadt folgen | dem Zitat des Modells glauben | ein erfundenes oder umformuliertes Zitat darf keine Freigabe auslösen |
| 2026-12-23 | Beispiele des App-Mocks als JSON, in pytest gegen `check()` geprüft | Beispiele nur in TypeScript | die App testet sonst gegen veraltete Antworten |
| 2026-12-24 | Beschädigtes Gefahrgut nicht weitergeben, unbeschädigtes mit Hinweis | immer erlauben; nie erlauben | Brand- und Auslaufgefahr beim nächsten Besitzer, ohne Funktionierendes zu verschrotten |
| 2026-12-24 | Positivliste der Wege je Gefahrgut-Kategorie in `check.py` | nur auf das Zitat verlassen | ein echtes, aber fremdes Zitat („Grünabfuhr“) reichte sonst für einen Akku |
| 2026-12-24 | Ausnahmen der Stadt übernehmen (Glüh- und Halogenlampen, leere Farbeimer), Kleber nicht | Konzept strenger als die Stadt | die App soll der Stadt folgen; beim Kleber kann ein Foto flüssig und eingetrocknet nicht trennen |
| 2026-12-24 | `cooling_heating_device` nur für große Geräte mit Kältemittel oder Öl | jedes Heizgerät | Heizlüfter sind laut Stadt Elektrokleingeräte |
| 2026-12-24 | Mehrere Gegenstände auf einem Foto: Feld `multiple_items`, dann neues Foto | den größten raten | ein Vorschlag für den falschen Gegenstand ist schlimmer als eine Rückfrage |
| 2026-12-24 | API asynchron: Analyse starten, Ergebnis abfragen (Polling) | ein synchroner Aufruf | API Gateway bricht nach 29 s ab, der Agent kann länger brauchen |
| 2026-12-24 | Namen in der Messung nach ganzen Wörtern vergleichen | Teilwort | „Akku“ soll nicht in „Akkuschrauber“ als erkannt zählen |
| 2026-12-24 | Beschriftung „Freigeben“ und „Verwerfen“ mit dem Satz „Die App verschickt nichts …“ | „Erledigt“, „Später“ | sagt genau, was passiert, und dass nichts ohne Nutzer geschieht |
| 2026-12-24 | Kühlgeräte nie über den Handel | Rücknahme beim Kauf eines neuen Geräts | das Abfall-ABC nennt nur Metallabfuhr und Deponie Brandholz |
| 2026-12-24 | Abfall-ABC höchstens 12 Monate alt | kein Höchstalter | Regeln und Termine ändern sich, lieber keine Antwort als eine veraltete |
