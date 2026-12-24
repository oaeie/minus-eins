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

**Ohne AWS vorbereitet:** Lambdas in `backend/`, Pulumi-Programm in `infra/stack.py`, Paket mit `infra/build-lambda.sh`. Noch nicht gebaut: Anmeldung der App bei Cognito (ohne Token antwortet die API mit 401), `connect-src` der Meta-CSP der App für den S3-Upload, Zähler der Gegenstände im Backend.

**Deploy (kostet Geld, erst nach Freigabe):**

1. `uv run minus-eins fetch-waste-guide` und `uv run minus-eins documents`
2. `data/collection-points.csv` aus den Seiten der Stadt füllen, Spalten `name;route;address;opening_hours;as_of`
3. `infra/build-lambda.sh`
4. `pulumi stack init dev`, dann `pulumi config set aws:region eu-central-1` und `pulumi config set minus-eins:modelId eu.amazon.nova-2-lite-v1:0`
5. **Pflicht:** E-Mail für die Alarme: `pulumi config set --secret minus-eins:alertEmail <ADRESSE>`. Ohne sie bricht `pulumi up` ab. Nach dem Deploy die Bestätigungsmail von AWS Notifications anklicken, sonst kommt nichts an.
6. `pulumi preview`, danach `pulumi up`
7. Dokumente nach `documents_bucket` kopieren und `aws bedrock-agent start-ingestion-job` mit `knowledge_base_id` und `data_source_id` aus `pulumi stack output`
8. Den einen Nutzer anlegen: `aws cognito-idp admin-create-user`

**Wenn die Bremse gezogen wurde:** Ursache in der Alarm-Mail und den Logs ansehen, dann `uv run minus-eins release-brake`. Der Befehl hebt die Concurrency 0 auf, kehrt die Bedrock-Sperre des Budgets um und setzt Alarme, die noch auf ALARM stehen, auf OK, damit sie wieder auslösen können. Das Budget sperrt in Stufen (100, 200, 300 %, einstellbar mit `minus-eins:brakeSteps`). Der Befehl hebt nur die ausgelösten Stufen auf und nennt die nächste. Eine aufgehobene Stufe greift im selben Monat nicht noch einmal. Die Budget-Sperre fällt sonst spätestens zum Monatsanfang weg, die Concurrency nie von selbst.

**Offene Frage:** Was passiert, wenn Bedrock gerade drosselt?
