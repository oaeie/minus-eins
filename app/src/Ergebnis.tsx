import type { Analyse } from './api/typen'
import { AKTION, WEG } from './texte'

interface Props {
  analyse: Analyse
  onFreigeben: () => void
  onVerwerfen: () => void
  onNeuesFoto: () => void
}

// Zeigt Vorschlag und Prüfung. Freigeben geht nur, wenn die festen Regeln es erlauben.
export function Ergebnis({ analyse, onFreigeben, onVerwerfen, onNeuesFoto }: Props) {
  const { erkennung, vorschlag, pruefung } = analyse

  return (
    <section className="karte" aria-label="Ergebnis">
      <h2>{erkennung.gegenstand}</h2>

      {pruefung.status === 'freigabe_moeglich' && (
        <>
          <p className="vorschlag">
            <strong>{AKTION[vorschlag.aktion]}</strong>
            {vorschlag.entsorgungsweg && <> über {WEG[vorschlag.entsorgungsweg]}</>}
          </p>
          <p>{vorschlag.begruendung}</p>
          {vorschlag.textstelle && (
            <blockquote>
              {vorschlag.textstelle.abfallart}: {vorschlag.textstelle.entsorgungsweg}
              <footer>Quelle: {vorschlag.textstelle.quelle}</footer>
            </blockquote>
          )}
          <div className="knoepfe">
            <button type="button" className="haupt" onClick={onFreigeben}>
              Freigeben
            </button>
            <button type="button" onClick={onVerwerfen}>
              Verwerfen
            </button>
          </div>
        </>
      )}

      {pruefung.status === 'verweis' && (
        <>
          <p role="alert">{pruefung.grund}</p>
          <div className="knoepfe">
            <button type="button" onClick={onVerwerfen}>
              Verstanden
            </button>
          </div>
        </>
      )}

      {pruefung.status === 'neues_foto' && (
        <>
          <p role="alert">{pruefung.grund}</p>
          <div className="knoepfe">
            <button type="button" className="haupt" onClick={onNeuesFoto}>
              Neues Foto
            </button>
          </div>
        </>
      )}
    </section>
  )
}
