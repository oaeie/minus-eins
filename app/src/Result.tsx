import { useEffect, useId, useRef, type ReactNode } from 'react'
import type { Analysis } from './api/types'
import { ACTION, ROUTE, WASTE_ADVICE_URL, WASTE_GUIDE_URL } from './labels'

interface Props {
  analysis: Analysis
  busy?: boolean // a decision is being saved: no second tap
  notice?: string
  onApprove: () => void
  onDiscard: () => void
  onAcknowledge: () => void
  onNewPhoto: () => void
  onDescribe: () => void
  onCancel: () => void
}

// Opens in a new tab; screen readers hear that, sighted users see the arrow.
function ExternalLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {children}{' '}
      <span aria-hidden="true">↗</span>
      <span className="visually-hidden">(öffnet neuen Tab)</span>
    </a>
  )
}

// A button that stays focusable while locked: `disabled` would drop the keyboard focus to the
// page, and a screen reader would hear nothing. aria-disabled keeps it, the guard ignores taps.
function LockableButton(props: {
  busy: boolean
  primary?: boolean
  onClick: () => void
  children: ReactNode
}) {
  return (
    <button
      type="button"
      className={props.primary ? 'primary' : undefined}
      aria-disabled={props.busy || undefined}
      onClick={() => {
        if (!props.busy) props.onClick()
      }}
    >
      {props.children}
    </button>
  )
}

function ProposalText({ analysis }: { analysis: Analysis }) {
  const { proposal } = analysis
  return (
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
          <ExternalLink href={WASTE_GUIDE_URL}>Im Abfall-ABC nachlesen</ExternalLink>
        </figure>
      )}
      <p className="hint">Die App verschickt nichts und stellt nichts ein. Du entscheidest.</p>
    </>
  )
}

// Shows proposal and check. Approval is only possible when the fixed rules allow it.
export function Result({
  analysis,
  busy = false,
  notice,
  onApprove,
  onDiscard,
  onAcknowledge,
  onNewPhoto,
  onDescribe,
  onCancel,
}: Props) {
  const { recognition, check } = analysis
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
    <section className="card" aria-labelledby={headingId}>
      <h2 id={headingId} ref={heading} tabIndex={-1}>
        {title}
      </h2>

      {notice && (
        <p className="notice" role="alert">
          {notice}
        </p>
      )}

      {check.status === 'approval_possible' && (
        <>
          <ProposalText analysis={analysis} />
          <div className="buttons">
            <LockableButton primary busy={busy} onClick={onApprove}>
              {busy ? 'Speichert …' : 'Freigeben'}
            </LockableButton>
            <LockableButton busy={busy} onClick={onDiscard}>
              Verwerfen
            </LockableButton>
          </div>
        </>
      )}

      {check.status === 'confirmation_needed' && (
        // The city allows this bin only under a condition the photo cannot show: the user says.
        <>
          <ProposalText analysis={analysis} />
          <p className="question">
            <strong>{check.question}</strong>
          </p>
          <div className="buttons">
            <LockableButton primary busy={busy} onClick={onApprove}>
              {busy ? 'Speichert …' : 'Ja, freigeben'}
            </LockableButton>
            <LockableButton busy={busy} onClick={onDiscard}>
              Nein
            </LockableButton>
          </div>
        </>
      )}

      {check.status === 'referral' && (
        <>
          <p>{check.reason}</p>
          <p>
            <ExternalLink href={WASTE_ADVICE_URL}>Kontakt zur Abfallberatung</ExternalLink>
          </p>
          <p>
            <ExternalLink href={WASTE_GUIDE_URL}>Im Abfall-ABC nachlesen</ExternalLink>
          </p>
          <div className="buttons">
            <LockableButton busy={busy} onClick={onAcknowledge}>
              {busy ? 'Speichert …' : 'Verstanden'}
            </LockableButton>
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
            <button type="button" onClick={onDescribe}>
              Beschreiben
            </button>
            <button type="button" onClick={onCancel}>
              Abbrechen
            </button>
          </div>
        </>
      )}
    </section>
  )
}
