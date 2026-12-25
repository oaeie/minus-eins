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
- [ ] Alles mit CDK auf- und abbaubar, Kontonummern und Domains nur in `.env` (nicht in Git)

**Entscheiden und abnehmen**

- [ ] IAM-Policy der Lambda abnehmen: Wofür braucht sie jedes einzelne Recht?
- [x] Wie soll sich „Weg“ anfühlen? Sichtbares „Weg damit!“ mit Häkchen, der Zähler springt (ruhig bei reduzierter Bewegung)

**Ohne AWS vorbereitet:** Lambdas in `backend/`, CDK-Stack in `infra/stack.py`, Paket mit `infra/build-lambda.sh`. Noch nicht gebaut: Anmeldung der App bei Cognito (ohne Token antwortet die API mit 401), `connect-src` der Meta-CSP der App für den S3-Upload, Zähler der Gegenstände im Backend.

**Deploy (kostet Geld, erst nach Freigabe):**

1. `uv run minus-eins fetch-waste-guide` und `uv run minus-eins documents`
2. `data/collection-points.csv` aus den Seiten der Stadt füllen, Spalten `name;route;address;opening_hours;as_of`
3. `infra/build-lambda.sh`
4. In `.env`: `AWS_REGION`, `MODEL_ID` und **Pflicht** `ALERT_EMAIL` sowie `PRICE_INPUT`/`PRICE_OUTPUT` (aktuelle Preise, über aws-knowledge prüfen) für die Alarme. Ohne sie bricht `cdk` ab. Jede Synthese prüft den Stack mit cdk-nag; was bewusst abweicht, steht mit Grund in `infra/checks.py`.
5. Einmal pro Konto und Region, in `infra/`: `npm ci`, dann `npx cdk bootstrap`. Legt den Stack `CDKToolkit` an (S3-Bucket für das Lambda-Paket, IAM-Rollen für den Deploy), im Leerlauf fast 0 $.
6. `npx cdk diff`, danach `npx cdk deploy`. Bei neuen IAM-Rechten fragt CDK nach (`requireApproval: broadening`). Schlägt etwas fehl, rollt CloudFormation selbst zurück.
7. Die Bestätigungsmail von AWS Notifications anklicken, sonst kommen keine Alarme an.
8. Dokumente nach `DocumentsBucket` kopieren und `aws bedrock-agent start-ingestion-job` mit `KnowledgeBaseId` und `DataSourceId` aus den Outputs von `cdk deploy`
9. Den einen Nutzer anlegen: `aws cognito-idp admin-create-user`
10. App hochladen: `aws s3 sync app/dist s3://<AppBucket> --delete`, danach `index.html` noch einmal mit `--cache-control no-cache`, sonst liefert CloudFront bis zu 24 h die alte Fassung.
11. Einmal eine Analyse als Rauchtest. Kommt `AccessDenied` mit einem `project/…` in der Meldung (Bedrock Projects, noch Vorschau), fehlt der Analyse-Rolle das Recht auf das Standardprojekt.

**Abbauen:**

1. War die Bremse gezogen: erst `uv run minus-eins release-brake`. Hängt die Bedrock-Sperre noch an der Analyse-Rolle, scheitert das Löschen von Rolle und Policy.
2. Volle Buckets leeren, CDK hat keine Hilfs-Lambda dafür: `aws s3 rm s3://<BUCKET> --recursive` für `DocumentsBucket`, `AppBucket`, `PhotosBucket`.
3. `npx cdk destroy`
4. Alte Lambda-Pakete im Bootstrap-Bucket räumt `npx cdk gc` weg (jedes Deploy mit neuem Code legt eins ab, ~47 MB).

**Wenn die Bremse gezogen wurde:** Ursache in der Alarm-Mail und den Logs ansehen, dann `uv run minus-eins release-brake`. Der Befehl hebt die Concurrency 0 auf, kehrt die Bedrock-Sperre des Budgets um und setzt Alarme, die noch auf ALARM stehen, auf OK, damit sie wieder auslösen können. Das Budget sperrt in Stufen (100, 200, 300 %, einstellbar mit `BRAKE_STEPS` in `.env`). Der Befehl hebt nur die ausgelösten Stufen auf und nennt die nächste. Eine aufgehobene Stufe greift im selben Monat nicht noch einmal. Die Budget-Sperre fällt sonst spätestens zum Monatsanfang weg, die Concurrency nie von selbst. Mit `RESERVED_CONCURRENCY` in `.env` setzt der Befehl diesen Wert wieder statt die Reservierung zu löschen. Analysen, die beim Bremsen schon laufen, enden innerhalb des Lambda-Timeouts; neue Aufträge zeigt die App als „pausiert (Kostengrenze)“.

**Offene Frage:** Was passiert, wenn Bedrock gerade drosselt?
