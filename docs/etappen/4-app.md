# Etappe 4: App

**Fertig, wenn:** 30 eigene Gegenstände damit aus dem Haus sind.
**Themen:** Integration, IAM, Datenschutz, Beobachtbarkeit.

- [ ] Lambda mit API Gateway. Vorher klären: Hält der Agent das Zeitlimit ein, oder braucht es einen asynchronen Ablauf?
- [ ] Foto-Upload direkt nach S3 über signierte URL, automatische Löschung nach einem Tag
- [ ] DynamoDB: Gegenstände, Zähler, Annahmestellen mit aktuellen Öffnungszeiten
- [ ] Cognito mit genau einem Benutzer, Registrierung aus
- [ ] React: Kamera, Ergebnis mit Textstelle, Freigabe, „Weg“-Animation, Zähler
- [ ] CloudWatch: Kosten, Antwortzeit und Fehler pro Gegenstand
- [ ] Alles mit Pulumi auf- und abbaubar, Kontonummern und Domains nur in der Stack-Konfiguration (nicht in Git)

**Entscheiden und abnehmen**

- [ ] IAM-Policy der Lambda abnehmen: Wofür braucht sie jedes einzelne Recht?
- [ ] Wie soll sich „Weg“ anfühlen? Die Animation ist der Grund, die App gern zu benutzen

**Offene Frage:** Was passiert, wenn Bedrock gerade drosselt?
