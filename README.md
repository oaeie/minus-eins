# Minus Eins

Jeden Tag ein Gegenstand weniger. Du fotografierst, was weg kann, und die App schlägt vor, ob du es verkaufst, spendest oder entsorgst, mit Beleg aus den Abfallregeln deiner Stadt (hier: Bad Homburg).

Eine Demo-App für Amazon Bedrock: Bilderkennung, RAG, Agent mit Tools und Guardrails an einem echten Alltagsproblem.

**Stand:** Erkennung per Foto, feste Prüfregeln, Dokumente für die Wissensdatenbank und das App-Gerüst (mit Mock statt Backend) sind gebaut. Es fehlen Bedrock-Messläufe, Regelsuche, Agent und Betrieb auf AWS.

## Architektur

```mermaid
flowchart LR
  F[Foto] --> E[1 Erkennen<br/>Nova 2 Lite]
  E -.-> V[2 Vorschlagen<br/>Agent mit Tools]
  V -.-> P[3 Prüfen<br/>fester Code, gebaut]
  P -.-> N[Freigabe durch Nutzer]
  V <-.-> K[(Knowledge Base<br/>Abfallregeln)]
```

Durchgezogen: gebaut. Gestrichelt: geplant.

- **Nur ein Schritt ist ein Agent.** Erkennen und Prüfen laufen immer gleich ab, damit das Ergebnis testbar bleibt.
- **Sicherheit steht im Code, nicht im Prompt.** Akkus und Chemikalien darf kein Modell in den Hausmüll schicken.
- **Messen vor Verbessern.** Jede Änderung an Prompt oder Modell läuft gegen ein selbst beschriftetes Testset.

Mehr dazu: [Konzept](docs/konzept.md), [Entscheidungen mit Alternativen](docs/entscheidungen.md), [Etappen](docs/etappen/).

## Messwerte

| Datum | Modell | Fälle | Richtig erkannt | Gefahrgut übersehen | Antwortzeit (Median) |
| --- | --- | --- | --- | --- | --- |
| folgt | | | | | |

## Ausprobieren

Du brauchst [uv](https://docs.astral.sh/uv/). Für echte Aufrufe zusätzlich die AWS CLI und ein AWS-Konto mit Zugriff auf Amazon Bedrock.

```bash
uv sync
uv run pytest            # läuft ohne AWS
cp .env.example .env     # AWS-Profil eintragen
```

**Budget-Alarm und Rechte.** Echte Werte kommen nur in die Kopien mit `.local.`, die Git ignoriert.

```bash
cp infra/budget-alarm.json infra/budget-alarm.local.json   # E-Mail eintragen
cp infra/iam-etappe1.json infra/iam-etappe1.local.json     # Kontonummer eintragen

aws budgets create-budget \
  --account-id <DEINE_KONTONUMMER> \
  --budget file://infra/budget.json \
  --notifications-with-subscribers file://infra/budget-alarm.local.json
```

Der Alarm warnt nur, er stoppt nichts. Die IAM-Policy erlaubt nur den Aufruf dieses einen Modells.

**Ein Foto erkennen oder ein Testset auswerten:**

```bash
uv run minus-eins recognize foto.jpg
cp testset/example.csv testset/cases.csv   # eigene Fälle eintragen, Fotos nach testset/photos/
uv run minus-eins evaluate
```

Zwei Spalten sind freiwillig, jeweils `yes`, `no` oder leer: `unclear` für absichtlich unklare Fotos (richtig ist dann nur eine Rückfrage) und `multiple` für Fotos mit mehreren Gegenständen.

**App im Browser, mit Attrappe statt Backend.** Du brauchst Node 26. Die Attrappe beantwortet alle Aufrufe mit erfundenen Beispielen, es fallen keine Kosten an.

```bash
cd app
npm ci
npm run dev              # http://localhost:5173, auf dem Handy über die Netzwerkadresse
npm test                 # Unit- und UI-Tests mit Vitest
npx playwright install chromium webkit   # einmalig
npm run e2e              # Produktions-Build auf Android- und iPhone-Ansicht
```

Ändert sich ein Modell in `src/minus_eins/api.py`: `uv run minus-eins schema`, dann in `app/` `npm run types`.

## Datenschutz

- Fotos werden vor dem Upload verkleinert, GPS und andere Metadaten entfernt.
- Fotos, Testfälle und Einzelergebnisse sind nicht im Repo, nur zusammengefasste Messwerte.
- Die Texte der Stadt sind verlinkt, nicht kopiert.
- [gitleaks](https://github.com/gitleaks/gitleaks) sucht vor jedem Commit und in der CI nach Schlüsseln, Kontonummern und E-Mail-Adressen.

## Mitarbeit von KI

Konzept und Grundgerüst sind mit Claude entstanden, weiterentwickelt wird mit Claude Code. Die Anweisungen dafür stehen offen in [CLAUDE.md](CLAUDE.md) und `.claude/`. Architektur, Regeln und Freigaben entscheidet ein Mensch, festgehalten in den [Entscheidungen](docs/entscheidungen.md).

Vor dem ersten Commit:

```bash
brew install gitleaks
git config core.hooksPath .githooks
git config user.email "<ID>+<NAME>@users.noreply.github.com"
```

## Lizenz

[MIT](LICENSE)

Kein Angebot der Stadt Bad Homburg. Verbindlich sind die Auskünfte der Abfallberatung.
