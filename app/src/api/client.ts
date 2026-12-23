import type { Analyse, AnalyseAnfrage, Entscheidung, UploadZiel } from './typen'

// Alle Aufrufe des Backends. In der Entwicklung beantwortet sie die Attrappe in attrappe.ts.

export interface Backend {
  analysieren(foto: Blob): Promise<Analyse>
  entscheiden(entscheidung: Entscheidung): Promise<void>
}

async function json<T>(antwort: Response): Promise<T> {
  if (!antwort.ok) throw new Error(`Backend antwortet mit ${antwort.status}`)
  return (await antwort.json()) as T
}

export function backend(basis = '/api'): Backend {
  return {
    async analysieren(foto) {
      const ziel = await json<UploadZiel>(await fetch(`${basis}/upload-ziel`, { method: 'POST' }))
      const upload = await fetch(ziel.url, {
        method: 'PUT',
        body: await foto.arrayBuffer(), // Bytes statt Blob, das klappt im Browser und im Test
        headers: { 'Content-Type': 'image/jpeg' },
      })
      if (!upload.ok) throw new Error(`Upload fehlgeschlagen: ${upload.status}`)
      const anfrage: AnalyseAnfrage = { schluessel: ziel.schluessel }
      return json<Analyse>(
        await fetch(`${basis}/analyse`, {
          method: 'POST',
          body: JSON.stringify(anfrage),
          headers: { 'Content-Type': 'application/json' },
        }),
      )
    },
    async entscheiden(entscheidung) {
      const antwort = await fetch(`${basis}/entscheidung`, {
        method: 'POST',
        body: JSON.stringify(entscheidung),
        headers: { 'Content-Type': 'application/json' },
      })
      if (!antwort.ok) throw new Error(`Backend antwortet mit ${antwort.status}`)
    },
  }
}
