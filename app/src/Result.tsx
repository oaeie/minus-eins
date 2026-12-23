import { useEffect, useId, useRef } from 'react'
import type { Analysis } from './api/types'
import { ACTION, ROUTE, WASTE_GUIDE_URL } from './labels'

interface Props {
  analysis: Analysis
  busy?: boolean // a decision is being saved: no second tap
  notice?: string
  onApprove: () => void
  onDiscard: () => void
  onNewPhoto: () => void
}

// Shows proposal and check. Approval is only possible when the fixed rules allow it.
export function Result({ analysis, busy = false, notice, onApprove, onDiscard, onNewPhoto }: Props) {
  const { recognition, proposal, check } = analysis
  const headingId = useId()
  const heading = useRef<HTMLHeadingElement>(null)

  // Screen readers start at the new content instead of wherever the tapped button was.
  useEffect(() => heading.current?.focus(), [analysis.id])

  const title =
    check.status !== 'new_photo'
      ? recognition.item
      : check.rule === 'multiple_items'
        ? 'Mehrere Gegenstände'
        : 'Nicht sicher erkannt'

  return (
    <section className="card" aria-labelledby={headingId} aria-busy={busy}>
      <h2 id={headingId} ref={heading} tabIndex={-1}>
        {title}
      </h2>

      {notice && <p className="notice">{notice}</p>}

      {check.status === 'approval_possible' && (
        <>
          <p className="proposal">
            <strong>{ACTION[proposal.action]}</strong>
            {proposal.disposal_route && <> über {ROUTE[proposal.disposal_route]}</>}
          </p>
          <p>{proposal.reasoning}</p>
          {proposal.citation && (
            <figure>
              <figcaption>Laut Abfall-ABC Bad Homburg:</figcaption>
              <blockquote>
                {proposal.citation.waste_type}: {proposal.citation.disposal}
              </blockquote>
              <a href={WASTE_GUIDE_URL} target="_blank" rel="noopener noreferrer">
                Im Abfall-ABC nachlesen
              </a>
            </figure>
          )}
          <p className="hint">Die App verschickt nichts und stellt nichts ein. Du entscheidest.</p>
          <div className="buttons">
            <button type="button" className="primary" onClick={onApprove} disabled={busy}>
              {busy ? 'Wird gespeichert …' : 'Freigeben'}
            </button>
            <button type="button" onClick={onDiscard} disabled={busy}>
              Verwerfen
            </button>
          </div>
        </>
      )}

      {check.status === 'referral' && (
        <>
          <p>{check.reason}</p>
          <p>
            <a href={WASTE_GUIDE_URL} target="_blank" rel="noopener noreferrer">
              Im Abfall-ABC nachlesen
            </a>
          </p>
          <div className="buttons">
            <button type="button" onClick={onDiscard} disabled={busy}>
              Verstanden
            </button>
          </div>
        </>
      )}

      {check.status === 'new_photo' && (
        <>
          <p>{check.reason}</p>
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
