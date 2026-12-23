import type { Analysis } from './api/types'
import { ACTION, ROUTE } from './labels'

interface Props {
  analysis: Analysis
  onApprove: () => void
  onDiscard: () => void
  onNewPhoto: () => void
}

// Shows proposal and check. Approval is only possible when the fixed rules allow it.
export function Result({ analysis, onApprove, onDiscard, onNewPhoto }: Props) {
  const { recognition, proposal, check } = analysis

  return (
    <section className="card" aria-label="Ergebnis">
      <h2>{recognition.item}</h2>

      {check.status === 'approval_possible' && (
        <>
          <p className="proposal">
            <strong>{ACTION[proposal.action]}</strong>
            {proposal.disposal_route && <> über {ROUTE[proposal.disposal_route]}</>}
          </p>
          <p>{proposal.reasoning}</p>
          {proposal.citation && (
            <blockquote>
              {proposal.citation.waste_type}: {proposal.citation.disposal}
              <footer>Quelle: {proposal.citation.source}</footer>
            </blockquote>
          )}
          <div className="buttons">
            <button type="button" className="primary" onClick={onApprove}>
              Freigeben
            </button>
            <button type="button" onClick={onDiscard}>
              Verwerfen
            </button>
          </div>
        </>
      )}

      {check.status === 'referral' && (
        <>
          <p role="alert">{check.reason}</p>
          <div className="buttons">
            <button type="button" onClick={onDiscard}>
              Verstanden
            </button>
          </div>
        </>
      )}

      {check.status === 'new_photo' && (
        <>
          <p role="alert">{check.reason}</p>
          <div className="buttons">
            <button type="button" className="primary" onClick={onNewPhoto}>
              Neues Foto
            </button>
          </div>
        </>
      )}
    </section>
  )
}
