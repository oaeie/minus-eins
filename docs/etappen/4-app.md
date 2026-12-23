# Etappe 4: App

**Fertig, wenn:** 30 eigene Gegenstände damit aus dem Haus sind.
**Themen:** Integration, IAM, Datenschutz, Beobachtbarkeit.

- [ ] Lambda mit API Gateway, asynchron (entschieden): `POST /api/analysis` startet und gibt die ID zurück, `GET /api/analysis/{id}` liefert Status oder Ergebnis. Grund: API Gateway bricht nach 29 s ab
- [ ] Foto-Upload direkt nach S3 über signierte URL, automatische Löschung nach einem Tag. Presigned POST mit Größengrenze und `image/jpeg`, Schlüssel erzeugt der Server unter der Cognito-ID
- [ ] Lambda entfernt Metadaten noch einmal (`prepare_photo`), bevor das Foto zu Bedrock geht: der Browser ist nicht die einzige Sicherung
- [ ] Freigabe auf dem Server prüfen: nur bei gespeichertem Status `approval_possible`, idempotent je Analyse
- [ ] Fehlerformat mit `retryable`, boto3 mit Standard-Retries, Zeitlimits Bedrock < Lambda < API Gateway
- [ ] CloudFront: Response-Header (CSP mit S3-Upload-Host, HSTS, `frame-ancestors 'none'`, `nosniff`), Drosselung der API-Stage, Reserved Concurrency der Lambda
- [ ] DynamoDB: Gegenstände, Zähler, Annahmestellen mit aktuellen Öffnungszeiten
- [ ] Cognito mit genau einem Benutzer, Registrierung aus
- [ ] React: Kamera, Ergebnis mit Textstelle, Freigabe, „Weg“-Animation, Zähler
- [ ] CloudWatch: Kosten, Antwortzeit und Fehler pro Gegenstand
- [ ] Alles mit Pulumi auf- und abbaubar, Kontonummern und Domains nur in der Stack-Konfiguration (nicht in Git)

**Entscheiden und abnehmen**

- [ ] IAM-Policy der Lambda abnehmen: Wofür braucht sie jedes einzelne Recht?
- [ ] Wie soll sich „Weg“ anfühlen? Die Animation ist der Grund, die App gern zu benutzen

**Offene Frage:** Was passiert, wenn Bedrock gerade drosselt?
