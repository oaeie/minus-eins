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
| 2026-12-24 | API asynchron: Analyse starten, Ergebnis abfragen (Polling) | ein synchroner Aufruf | API Gateway bricht nach 29 s ab. Mehr gibt es nur per Quota-Antrag, nur für REST-APIs und auf Kosten der Drosselgrenze; der Agent kann länger brauchen |
| 2026-12-24 | Namen in der Messung nach ganzen Wörtern vergleichen | Teilwort | „Akku“ soll nicht in „Akkuschrauber“ als erkannt zählen |
| 2026-12-24 | Beschriftung „Freigeben“ und „Verwerfen“ mit dem Satz „Die App verschickt nichts …“ | „Erledigt“, „Später“ | sagt genau, was passiert, und dass nichts ohne Nutzer geschieht |
| 2026-12-24 | Kühlgeräte nie über den Handel | Rücknahme beim Kauf eines neuen Geräts | das Abfall-ABC nennt nur Metallabfuhr und Deponie Brandholz |
| 2026-12-24 | Abfall-ABC höchstens 12 Monate alt | kein Höchstalter | Regeln und Termine ändern sich, lieber keine Antwort als eine veraltete |
| 2026-12-24 | Gefahr auch aus Wörtern im Namen und im zitierten Eintrag ableiten („Akku“, „Lack“, „Kühl…“) | nur der Kategorie des Modells glauben | eine falsche Kategorie („Spielzeug“) darf die Gefahrgut-Regeln nicht abschalten |
| 2026-12-24 | Mehrere Gefahren: nur Wege, die für alle erlaubt sind; Ausnahmen der Stadt nur bei genau einer Gefahr | die erste Gefahr zählt | ein Gerät mit Akku ist Elektrogerät und Akku zugleich |
| 2026-12-24 | Steht im Eintrag kein Weg: Verweis an die Abfallberatung (`no_route`) | Weg des Modells übernehmen | „siehe Bauschutt“ und ähnliche Einträge nennen kein Ziel |
| 2026-12-24 | Zitat normalisiert vergleichen (Groß-/Kleinschreibung, Leerzeichen, Striche) | Zeichen für Zeichen | das Modell schreibt Striche und Leerzeichen anders, gemeint ist derselbe Eintrag |
| 2026-12-24 | Abgebrochenes Warten: „Nochmal versuchen“ fragt dieselbe Analyse erneut ab | neu hochladen und neu analysieren | die Analyse läuft auf dem Server weiter; ein zweiter Modellaufruf kostet doppelt |
| 2026-12-24 | Ausnahmen der Haustonne nur mit passendem Namen (Wortliste) und nach Rückfrage (`confirmation_needed`) | nur am Zitat festmachen; Ausnahmen streichen | das Zitat wählt das Modell; ob Farbe eingetrocknet oder eine Lampe eine Glühbirne ist, zeigt kein Foto sicher |
| 2026-12-24 | Akku, Elektrogerät oder Chemikalie mit unklarem Zustand: nicht weitergeben, Verweis | wie unbeschädigt behandeln | ein Schaden, den das Foto nicht zeigt, ist trotzdem einer |
| 2026-12-24 | Nachtspeicheröfen sind Elektrogeräte, kein `cooling_heating_device` | bei den Wärmegeräten lassen | die Stadt nennt Spezialentsorger, nicht Metallabfuhr oder Deponie; der Weg endet beim Verweis |
| 2026-12-24 | `lighting` nur für Leuchtmittel, Medikamente sind `other` | Lampen und Medikamente wie bisher | eine Stehlampe ist ein Elektrogerät; Medikamente gehören laut Stadt in die Restmülltonne |
| 2026-12-24 | Heizlüfter im Testset als `electrical_device` beschriftet, vor dem ersten Messlauf | Label lassen | das Label widersprach der Entscheidung zu den Heizgeräten, nicht dem Modell zuliebe |
| 2026-12-24 | Messung: richtig nur ohne Rückfrage; Spalten `unclear` und `multiple` im Testset | jede richtige Antwort zählt | eine Antwort mit `low` sieht der Nutzer nie, sie hilft ihm nicht |
| 2026-12-24 | Texteingabe statt Foto schon jetzt im Vertrag und in der App | erst in Etappe 3 | manche Dinge lassen sich schlecht fotografieren; der Vertrag steht, bevor das Backend entsteht |
| 2026-12-24 | Zurück-Taste führt zum Start (ein History-Eintrag je Besuch) | Zurück verlässt die App | sonst ist das Ergebnis mit einem Wisch weg |
| 2026-12-24 | „Weg damit“ sichtbar nach jeder Freigabe, Zähler springt | nur der Zähler ändert sich | der Moment des Loswerdens ist der Grund, die App zu benutzen |
| 2026-12-24 | Galerie als zweiter Button, Kamera bleibt der erste | nur Kamera; nur Galerie | Fotos von früher sollen gehen, ohne die Kamera zu verstecken |
| 2026-12-24 | Zitat bei harmlosen Gegenständen gegen die Retrieve-Treffer prüfen (Etappe 3) | nichts tun; Wortliste je Eintrag | ein echtes, aber fremdes Zitat gibt sonst ein Sofa frei |
| 2026-12-24 | Kostenbremse: Budget Action und CloudWatch-Alarm setzen die Lambda auf Reserved Concurrency 0 | nur Warnung per E-Mail | ein Alarm um Mitternacht hält nichts an |
| 2026-12-24 | Ein Hook für Bash sperrt Merges, das Überspringen der Git-Hooks, `core.hooksPath`, jeden Force-Push und Schreibzugriffe über `gh api`; seltene gh-Befehle fragen nach; ohne jq wird alles gesperrt | nur Deny-Regeln | Deny-Regeln greifen nur bei genau einer Schreibweise; eine Prüfung, die nicht lesen kann, darf nicht durchlassen |
| 2026-12-24 | uv nimmt nur Releases, die älter als 7 Tage sind (`exclude-newer`) | immer das Neueste | ein gekapertes Paket ist meist binnen Tagen entdeckt und zurückgezogen |
| 2026-12-24 | CI prüft, dass jeder Commit eines PRs nur Noreply-Adressen trägt; nur Hashes im Log | nur der lokale Hook | der lokale Hook lässt sich abschalten, die CI nicht |
| 2026-12-24 | Kostenbremse technisch: Budget und Alarm melden an SNS, eine kleine Lambda setzt die Reserved Concurrency der Analyse auf 0; zusätzlich verbietet eine Budget Action der Analyse-Rolle Bedrock | Budget Action direkt auf die Lambda | Budget Actions kennen nur IAM-Policy, SCP und EC2/RDS |
| 2026-12-24 | Reserved Concurrency der Analyse nur auf Wunsch (Stack-Konfiguration) | fest reservieren | Reservieren geht nur, wenn 100 Einheiten im Konto frei bleiben; neue Konten haben oft nur 10. Auf 0 setzen geht immer |
| 2026-12-24 | Tools des Agenten laufen nacheinander | gleichzeitig (Standard in Strands) | gleichzeitig sehen alle Hooks einer Runde denselben Zähler, die Obergrenze greift dann nicht |
| 2026-12-24 | Lambda-Code liegt in S3 unter einem Namen aus seinem Inhalt (Hash; seit CDK im Bootstrap-Bucket) | direkter Upload | gepackt 47 MB, die Grenze für den direkten Upload liegt bei 50 MB |
| 2026-12-24 | Die API läuft über CloudFront unter `/api` | eigene Adresse für die API | eine Herkunft: CSP und CORS bleiben einfach |
| 2026-12-24 | Die Analyse löscht das Foto direkt nach dem Lesen; die Lifecycle-Regel bleibt als zweite Sicherung | nur Lifecycle nach einem Tag | nach der Analyse braucht niemand das Foto |
| 2026-12-24 | Beim Neuladen des Abfall-ABC stoppt jeder Wegfall, bis `--accept-removals` ihn bestätigt | nur anzeigen | eine still verschwundene Regel fällt sonst erst in der Messung auf |
| 2026-12-24 | Python 3.14 lokal, in der CI und auf Lambda | 3.12 | eine Version überall; Lambda unterstützt 3.14 bis 2030, alle Pakete haben Wheels dafür |
| 2026-12-24 | Rollen für Bedrock und Budgets nur mit `aws:SourceAccount` und `aws:SourceArn`; Lambda-Rollen ohne Bedingung | überall nur `aws:SourceAccount` | so zeigt es die AWS-Doku je Dienst; die Budget-Rolle darf nur die Bedrock-Sperre anhängen |
| 2026-12-24 | Beim Neuladen stoppen nur weggefallene Einträge, geänderte Wege werden angezeigt und übernommen | auch Änderungen stoppen | Änderungen sind meist echte Regeländerungen der Stadt; `check.py` prüft das Zitat ohnehin gegen den aktuellen Text |
| 2026-12-24 | Die Kostenbremse löst nur ein Mensch mit `minus-eins release-brake` (Concurrency, Bedrock-Sperre, Alarme wieder scharf) | automatisch nach Zeit oder zum Monatsanfang | wer die Ursache nicht kennt, zahlt sonst zweimal; die Sperre des Budgets fällt zum Monatsanfang ohnehin weg |
| 2026-12-24 | Eine E-Mail für Alarme ist Pflicht beim Deploy (`ALERT_EMAIL` in `.env`) | optional | sonst hält die Bremse die App still an, und niemand merkt es |
| 2026-12-24 | Budget-Sperre in Stufen bei 100, 200 und 300 % (einstellbar mit `BRAKE_STEPS`) | eine Stufe bei 100 % | eine aufgehobene Stufe bleibt bis Monatsende aus; so gibt das Lösen nur eine Stufe frei. Kostet nichts. Gegen die Verzögerung der Budget-Daten (bis zu einem Tag) helfen weiter nur die Alarme |
| 2026-12-25 | Infrastruktur mit CDK in Python | Pulumi; CDK in TypeScript; CloudFormation-YAML | State und Rollback bleiben in AWS; Python teilt Konstanten mit dem Backend (Timeouts, Namen der Bremse, Alarm-Dimension), Tests laufen in pytest |
| 2026-12-25 | Feature-Flags von CDK auf die empfohlenen Werte | CDK-Standardwerte | noch nichts deployt, also ohne Umbau; Tests synthetisieren mit denselben Flags aus `cdk.json` |
| 2026-12-25 | Buckets ohne `autoDeleteObjects` | Leeren per Hilfs-Lambda beim Abbau | die Hilfs-Lambda bräuchte weite S3-Rechte; volle Buckets werden vor `cdk destroy` von Hand geleert |
| 2026-12-25 | Schnelle Kostenalarme aus der eigenen Metrik `CostUsd`: über 5 % des Monatsbudgets pro Stunde oder 20 % pro Tag, dazu Analysen pro Stunde und Fehler der Brems-Lambda | Alarm nur auf Input-Tokens (2 Mio./h) | Budget-Daten kommen bis zu einen Tag spät; Output-Tokens kosten das Achtfache und fehlten; Preise kommen aus `.env` (Pflicht beim Deploy). **Schwellen abnehmen** |
| 2026-12-25 | Stack in Constructs geteilt (`infra/parts/`: Storage, KnowledgeBase, Guardrail, Backend, Api, Delivery, CostBrake) | eine große Klasse | AWS-Empfehlung „model with constructs, deploy with stacks“; nur vor dem ersten Deploy kostenlos, weil sich die logischen IDs ändern |
| 2026-12-25 | cdk-nag (AwsSolutions) bei jeder Synthese und im Test; Abweichungen mit Grund in `infra/checks.py` | kein Prüfwerkzeug | eine neue Ressource, die eine Regel bricht, fällt laut auf |
| 2026-12-25 | Gebremste Analyse endet mit Code `paused`, die App nennt die Kostengrenze | `internal` | sonst sieht der Nutzer nur „etwas ist schiefgegangen“ |
| 2026-12-25 | Foto-Bucket mit Suffix aus der Stack-ID statt Kontonummer | Kontonummer im Namen | die App zeigt den Upload-Host im Browser |
| 2026-12-25 | Guardrail-Version mit Hash der Konfiguration in der Beschreibung | feste Beschreibung `v1` | CloudFormation ersetzt eine Version nur, wenn sich ihre Eigenschaften ändern; sonst liefe die Analyse still mit alten Filtern |
