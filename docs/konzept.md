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

Betrieb ab Etappe 4: React über CloudFront und S3, Cognito, API Gateway, Lambda. Region Frankfurt, alles per CDK in Python.

## Feste Regeln (Schritt 3)

- Akku, Batterie, Chemikalie, Farbe, Leuchtmittel, Elektrogerät: nie Hausmüll. Ausnahmen nur, wo der Eintrag der Stadt es wörtlich sagt: getrocknete Dispersionsfarbe und Glüh- oder Halogenlampen in die Restmülltonne, restentleerte Dispersionsfarbeimer in den Gelben Sack. Dazu muss der Name passen (keine LED, kein Lack), und der Nutzer bestätigt, was das Foto nicht zeigt. Kleber nicht, weil ein Eintrag flüssig und eingetrocknet zusammenfasst.
- Gefahrgut nur auf festen Wegen (Positivliste): Akkus und Leuchtmittel zu Wertstoffhof, Handel oder Schadstoffsammlung, Elektrogeräte zu Wertstoffhof, Handel oder Metallabfuhr, Farben und Chemikalien zu Schadstoffsammlung, Wertstoffhof oder Recyclingfirma.
- Kühl- und Wärmegeräte (große Geräte mit Kältemittel oder Öl): nur Metallabfuhr oder Deponie Brandholz. Nicht Wertstoffhof, nicht Handel.
- Beschädigte Akkus, Elektrogeräte und Chemikalien werden nicht verkauft oder verschenkt, bei unklarem Zustand ebenso nicht. Unbeschädigte nur mit Hinweis, sie vorher zu prüfen.
- Gefahrgut erkennt `check.py` an Kategorie, Akku-Feld und Wörtern im Namen oder im zitierten Eintrag. Bei mehreren Gefahren gelten nur Wege, die für alle erlaubt sind.
- Das Zitat muss im Abfall-ABC stehen (Groß-/Kleinschreibung und Striche egal), und der Weg muss aus dem Text der Stadt folgen. Nennt der Eintrag keinen Weg: Verweis an die Abfallberatung.
- Keine Textstelle gefunden: kein Entsorgungsvorschlag, sondern Verweis an die Abfallberatung.
- Foto schlecht erkannt oder mehrere Gegenstände: neues Bild oder Texteingabe.
- Abfall-ABC älter als 12 Monate: wird nicht verwendet, erst neu laden.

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
