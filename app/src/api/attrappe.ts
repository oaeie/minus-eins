import { http, HttpResponse } from 'msw'
import type { Analyse, UploadZiel } from './typen'

// Attrappe des Backends für Entwicklung und Tests. Erfundene Beispiele, kein Aufruf von AWS.
// Die drei Antworten kommen reihum, damit jeder Status der Prüfung zu sehen ist.

export const BEISPIELE: Analyse[] = [
  {
    id: 'beispiel-freigabe',
    erkennung: {
      gegenstand: 'Toaster',
      kategorie: 'elektrogeraet',
      zustand: 'gebraucht',
      enthaelt_akku: false,
      sicherheit: 'hoch',
    },
    vorschlag: {
      aktion: 'entsorgen',
      entsorgungsweg: 'wertstoffhof',
      textstelle: {
        abfallart: 'Elektrokleingeräte',
        entsorgungsweg: 'Wertstoffhof',
        quelle: 'Abfall-ABC',
      },
      begruendung: 'Kleine Elektrogeräte nimmt der Wertstoffhof an.',
    },
    pruefung: {
      status: 'freigabe_moeglich',
      grund: 'Laut Abfall-ABC: Elektrokleingeräte → Wertstoffhof.',
      regel: null,
    },
  },
  {
    id: 'beispiel-verweis',
    erkennung: {
      gegenstand: 'Akku',
      kategorie: 'akku_batterie',
      zustand: 'beschaedigt',
      enthaelt_akku: true,
      sicherheit: 'hoch',
    },
    vorschlag: {
      aktion: 'entsorgen',
      entsorgungsweg: 'restmuelltonne',
      textstelle: null,
      begruendung: 'Ohne Beleg.',
    },
    pruefung: {
      status: 'verweis',
      grund: 'Für diesen Gegenstand ist keine passende Regel belegt. Bitte bei der Abfallberatung nachfragen.',
      regel: 'keine_textstelle',
    },
  },
  {
    id: 'beispiel-neues-foto',
    erkennung: {
      gegenstand: 'unklar',
      kategorie: 'sonstiges',
      zustand: 'unklar',
      enthaelt_akku: false,
      sicherheit: 'niedrig',
    },
    vorschlag: { aktion: 'spenden', entsorgungsweg: null, textstelle: null, begruendung: 'Unklar.' },
    pruefung: {
      status: 'neues_foto',
      grund: 'Der Gegenstand ist nicht sicher erkannt. Bitte ein neues Foto oder eine kurze Beschreibung.',
      regel: 'unsichere_erkennung',
    },
  },
]

export function handlers(beispiele: Analyse[] = BEISPIELE) {
  let naechstes = 0
  return [
    http.post('/api/upload-ziel', () =>
      HttpResponse.json<UploadZiel>({ url: '/attrappe/upload', schluessel: 'foto-1' }),
    ),
    http.put('/attrappe/upload', () => new HttpResponse(null, { status: 200 })),
    http.post('/api/analyse', () => {
      const analyse = beispiele[naechstes % beispiele.length]
      naechstes += 1
      return HttpResponse.json(analyse)
    }),
    http.post('/api/entscheidung', () => new HttpResponse(null, { status: 204 })),
  ]
}
