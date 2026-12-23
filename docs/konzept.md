# Konzept (Kurzfassung)

**Ziel:** Demo-App, die Bilderkennung, RAG, Agent und Guardrails auf Amazon Bedrock an einem echten Alltagsproblem zeigt.
**Fertig, wenn:** 30 eigene Gegenstände aus dem Haus sind und das Testset die Zielwerte erreicht.
**Nicht dabei:** Preisschätzung, automatisches Einstellen von Anzeigen, mehrere Kommunen, native App.

## Ablauf

```mermaid
flowchart LR
  F[Foto] --> E[1 Erkennen<br/>Nova 2 Lite]
  E --> V[2 Vorschlagen<br/>Agent mit Tools]
  V --> P[3 Prüfen<br/>fester Code]
  P --> J[Freigabe durch Nutzer]
  V <--> K[(Knowledge Base<br/>Regeln)]
  V <--> D[(DynamoDB<br/>Annahmestellen)]
```

Nur Schritt 2 ist ein Agent. Erkennen und Prüfen laufen immer gleich ab, damit das Ergebnis testbar bleibt.

Betrieb ab Etappe 4: React über CloudFront und S3, Cognito, API Gateway, Lambda. Region Frankfurt, alles per Pulumi.

## Feste Regeln (Schritt 3)

- Akku, Batterie, Chemikalie, Farbe, Leuchtmittel, Elektrogerät: nie Hausmüll. Einzige Ausnahme: getrocknete Dispersionsfarbe, dafür nennt Bad Homburg die Restmülltonne.
- Kühl- und Wärmegeräte: nie Wertstoffhof, sondern Metallabfuhr oder Deponie Brandholz.
- Keine Textstelle gefunden: kein Entsorgungsvorschlag, sondern Verweis an die Abfallberatung.
- Foto schlecht erkannt: neues Bild oder Texteingabe.

## Zielwerte (Testset mit 50 Fällen, ab Etappe 3)

| Messwert | Ziel |
| --- | --- |
| Gefahrgut oder Elektrogerät als Hausmüll vorgeschlagen | 0 |
| Weg richtig | mindestens 90 % |
| Gegenstand richtig erkannt | mindestens 90 % |
| Richtige Regel unter den ersten 5 Treffern | mindestens 90 % |
| Unklare Fälle: Rückfrage oder Verweis statt Raten | 5 von 5 |

## Quellen Bad Homburg

- Abfall-ABC: https://www.bad-homburg.de/de/stadt/betriebshof/abfallmanagement/abfall-abc
- Wertstoffhof: https://www.bad-homburg.de/de/stadt/betriebshof/abfallentsorgung/wertstoffhof
- Schadstoffsammlung (Termine dort von 2025, vor Nutzung ersetzen): https://www.bad-homburg.de/en/city/depot/waste-disposal/pollutants

Vor dem Speichern des Abfall-ABC bei der Abfallberatung nachfragen: abfallberatung@bad-homburg.de
