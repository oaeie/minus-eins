# Etappe 4: App

**Fertig, wenn:** 30 eigene Gegenstände damit aus dem Haus sind.
**Themen:** Integration, IAM, Datenschutz, Beobachtbarkeit.

- [ ] Lambda mit API Gateway, asynchron (entschieden): `POST /api/analysis` startet und gibt die ID zurück, `GET /api/analysis/{id}` liefert Status oder Ergebnis. Grund: API Gateway bricht nach 29 s ab
- [ ] Zwei Lambdas: eine nimmt an und antwortet sofort, eine analysiert (asynchron aufgerufen, `MaximumRetryAttempts=0` oder idempotent je Analyse, On-Failure-Ziel setzt den Status `failed`)
- [ ] Zeitlimits neu: Bedrock-Aufruf < Analyse-Lambda < Wartezeit der App (90 s); die Annahme-Lambda bleibt weit unter 29 s
- [ ] Aufträge in DynamoDB mit TTL; `GET` liefert nur Analysen der eigenen Cognito-ID (sonst 404, Schutz gegen IDOR)
- [ ] Foto-Upload direkt nach S3 über signierte URL. Presigned POST mit Größengrenze und `image/jpeg`, Schlüssel erzeugt der Server unter der Cognito-ID. Löschung per Lifecycle nach einem Tag; S3 führt sie verzögert aus, also „nach 1–2 Tagen“ zusagen
- [ ] Bucket: Block Public Access, kein Versioning (sonst bleiben gelöschte Fotos), Bucket Policy mit `aws:SecureTransport`
- [ ] Lambda entfernt Metadaten noch einmal (`prepare_photo`), bevor das Foto zu Bedrock geht: der Browser ist nicht die einzige Sicherung
- [ ] Freigabe auf dem Server prüfen: nur bei gespeichertem Status `approval_possible` oder `confirmation_needed`, idempotent je Analyse
- [ ] Fehlerformat mit `retryable`, boto3 mit Standard-Retries, Zeitlimits Bedrock < Lambda < API Gateway
- [ ] CloudFront: Response-Header (CSP mit S3-Upload-Host, HSTS, `frame-ancestors 'none'`, `nosniff`), Drosselung der API-Stage, Reserved Concurrency der Lambda
- [ ] DynamoDB: Gegenstände, Zähler, Annahmestellen mit aktuellen Öffnungszeiten
- [ ] Cognito mit genau einem Benutzer, Registrierung aus
- [x] React: Kamera, Galerie, Texteingabe, Ergebnis mit Textstelle, Freigabe, Rückfrage, „Weg damit“, Zähler, Zurück-Taste
- [ ] CloudWatch: Kosten, Antwortzeit und Fehler pro Gegenstand. Log-Retention 14 Tage, keine Fotos und keine Modellantworten im Log, Model Invocation Logging aus
- [ ] Daten bleiben in der EU: nur `eu.*`-Profile, kein `global.*`; Strands bekommt `region_name` aus `.env`
- [ ] Kostenbremse (entschieden): Budget Action und CloudWatch-Alarm setzen die Reserved Concurrency der Analyse-Lambda auf 0. Vorher Kosten im Leerlauf nennen
- [ ] Alles mit Pulumi auf- und abbaubar, Kontonummern und Domains nur in der Stack-Konfiguration (nicht in Git)

**Entscheiden und abnehmen**

- [ ] IAM-Policy der Lambda abnehmen: Wofür braucht sie jedes einzelne Recht?
- [x] Wie soll sich „Weg“ anfühlen? Sichtbares „Weg damit!“ mit Häkchen, der Zähler springt (ruhig bei reduzierter Bewegung)

**Offene Frage:** Was passiert, wenn Bedrock gerade drosselt?
