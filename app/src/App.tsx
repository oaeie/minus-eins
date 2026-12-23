import { useRef, useState } from 'react'
import { backend as echtesBackend, type Backend } from './api/client'
import type { Analyse } from './api/typen'
import { fotoVorbereiten as echtesVorbereiten } from './bild'
import { Ergebnis } from './Ergebnis'

const ZAEHLER_SCHLUESSEL = 'minus-eins.weg'

type Zustand =
  | { art: 'start' }
  | { art: 'laedt' }
  | { art: 'ergebnis'; analyse: Analyse }
  | { art: 'fehler'; meldung: string }

interface Props {
  backend?: Backend
  vorbereiten?: (foto: Blob) => Promise<Blob>
}

function zaehlerLesen(): number {
  return Number(localStorage.getItem(ZAEHLER_SCHLUESSEL) ?? '0')
}

// Backend und Bildvorbereitung werden übergeben, damit Tests sie ersetzen können.
export default function App({ backend = echtesBackend(), vorbereiten = echtesVorbereiten }: Props) {
  const [zustand, setZustand] = useState<Zustand>({ art: 'start' })
  const [weg, setWeg] = useState(zaehlerLesen)
  const eingabe = useRef<HTMLInputElement>(null)

  async function fotoGewaehlt(datei: File | undefined) {
    if (!datei) return
    setZustand({ art: 'laedt' })
    try {
      const analyse = await backend.analysieren(await vorbereiten(datei))
      setZustand({ art: 'ergebnis', analyse })
    } catch (fehler) {
      setZustand({ art: 'fehler', meldung: String(fehler) })
    }
  }

  async function entscheiden(analyse: Analyse, freigegeben: boolean) {
    try {
      await backend.entscheiden({ id: analyse.id, freigegeben })
      if (freigegeben) {
        const neu = weg + 1
        localStorage.setItem(ZAEHLER_SCHLUESSEL, String(neu))
        setWeg(neu)
      }
      setZustand({ art: 'start' })
    } catch (fehler) {
      setZustand({ art: 'fehler', meldung: String(fehler) })
    }
  }

  function neuesFoto() {
    setZustand({ art: 'start' })
    eingabe.current?.click()
  }

  return (
    <main>
      <header>
        <h1>Minus Eins</h1>
        <p className="zaehler" aria-label="Gegenstände weg">
          {weg} weg
        </p>
      </header>

      {/* capture öffnet auf dem Handy direkt die Rückkamera */}
      <input
        ref={eingabe}
        id="foto"
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        onChange={(e) => {
          void fotoGewaehlt(e.target.files?.[0])
          e.target.value = ''
        }}
      />

      {zustand.art === 'start' && (
        <label htmlFor="foto" className="knopf haupt gross">
          Foto machen
        </label>
      )}

      {zustand.art === 'laedt' && <p aria-live="polite">Wird erkannt …</p>}

      {zustand.art === 'ergebnis' && (
        <Ergebnis
          analyse={zustand.analyse}
          onFreigeben={() => void entscheiden(zustand.analyse, true)}
          onVerwerfen={() => void entscheiden(zustand.analyse, false)}
          onNeuesFoto={neuesFoto}
        />
      )}

      {zustand.art === 'fehler' && (
        <section className="karte" role="alert">
          <p>Das hat nicht geklappt: {zustand.meldung}</p>
          <button type="button" onClick={() => setZustand({ art: 'start' })}>
            Zurück
          </button>
        </section>
      )}
    </main>
  )
}
