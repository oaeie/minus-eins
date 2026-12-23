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
