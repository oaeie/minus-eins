import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { EXAMPLES } from './api/mock'
import type { Analysis } from './api/types'
import { WASTE_ADVICE_URL, WASTE_GUIDE_URL } from './labels'
import { Result } from './Result'

const [approval, referral, newPhoto, confirmation] = EXAMPLES as [
  Analysis,
  Analysis,
  Analysis,
  Analysis,
]

function show(analysis: Analysis, extra: { busy?: boolean; notice?: string } = {}) {
  const handlers = {
    onApprove: vi.fn(),
    onDiscard: vi.fn(),
    onAcknowledge: vi.fn(),
    onNewPhoto: vi.fn(),
    onDescribe: vi.fn(),
    onCancel: vi.fn(),
  }
  render(<Result analysis={analysis} {...extra} {...handlers} />)
  return { user: userEvent.setup(), ...handlers }
}

function region(name: string) {
  return screen.getByRole('region', { name })
}

describe('approval possible', () => {
  it('shows item, action, route, reasoning and the citation with a link to the source', () => {
    show(approval)
    const result = region('Toaster')
    expect(within(result).getByRole('heading', { name: 'Toaster' })).toHaveFocus()
    expect(result).toHaveTextContent('Entsorgen über Wertstoffhof')
    expect(result).toHaveTextContent('Kleine Elektrogeräte nimmt der Wertstoffhof an.')
    expect(result).toHaveTextContent('Laut Abfall-ABC Bad Homburg:')
    expect(result).toHaveTextContent('Elektrokleingeräte: Wertstoffhof')
    const link = within(result).getByRole('link', { name: /Im Abfall-ABC nachlesen/ })
    expect(link).toHaveAttribute('href', WASTE_GUIDE_URL)
    expect(link).toHaveAttribute('rel', 'noopener noreferrer') // the city page gets no handle back
    expect(link).toHaveAccessibleName('Im Abfall-ABC nachlesen (öffnet neuen Tab)')
  })

  it('says that nothing happens without the user', () => {
    show(approval)
    expect(screen.getByText(/verschickt nichts und stellt nichts ein/)).toBeInTheDocument()
  })

  it('approve and discard call their handlers', async () => {
    const { user, onApprove, onDiscard, onNewPhoto } = show(approval)
    await user.click(screen.getByRole('button', { name: 'Freigeben' }))
    await user.click(screen.getByRole('button', { name: 'Verwerfen' }))
    expect(onApprove).toHaveBeenCalledOnce()
    expect(onDiscard).toHaveBeenCalledOnce()
    expect(onNewPhoto).not.toHaveBeenCalled()
  })

  it('while saving, both buttons are locked but stay focusable', async () => {
    const { user, onApprove, onDiscard } = show(approval, { busy: true })
    const approve = screen.getByRole('button', { name: 'Speichert …' })
    const discard = screen.getByRole('button', { name: 'Verwerfen' })
    expect(approve).toHaveAttribute('aria-disabled', 'true')
    expect(discard).toHaveAttribute('aria-disabled', 'true')
    expect(approve).toBeEnabled() // focusable: `disabled` would drop the keyboard focus
    await user.click(approve)
    await user.click(discard)
    expect(onApprove).not.toHaveBeenCalled()
    expect(onDiscard).not.toHaveBeenCalled()
  })

  it('announces a notice when given', () => {
    show(approval, { notice: 'Nicht gespeichert. Bitte nochmal tippen.' })
    expect(screen.getByRole('alert')).toHaveTextContent('Nicht gespeichert. Bitte nochmal tippen.')
  })

  it('selling needs neither route nor citation', () => {
    show({
      ...approval,
      proposal: { action: 'sell', disposal_route: null, citation: null, reasoning: 'Gut erhalten.' },
      check: { status: 'approval_possible', reason: 'Verkaufen ist möglich.', rule: null },
    })
    const result = region('Toaster')
    expect(within(result).getByText('Verkaufen')).toBeInTheDocument()
    expect(result).not.toHaveTextContent('über')
    expect(result.querySelector('blockquote')).toBeNull()
  })
})

describe('referral', () => {
  it('shows the reason, a way to read up, and never offers approval', () => {
    show(referral)
    const result = region('Akku')
    expect(result).toHaveTextContent('Abfallberatung')
    expect(within(result).getByRole('link', { name: /Kontakt zur Abfallberatung/ })).toHaveAttribute(
      'href',
      WASTE_ADVICE_URL,
    )
    expect(within(result).getByRole('link', { name: /Im Abfall-ABC nachlesen/ })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
  })

  it('hides the proposed route, because the check rejected it', () => {
    show(referral)
    expect(region('Akku')).not.toHaveTextContent('Restmülltonne')
  })

  it('"Verstanden" acknowledges', async () => {
    const { user, onAcknowledge, onDiscard, onApprove } = show(referral)
    await user.click(screen.getByRole('button', { name: 'Verstanden' }))
    expect(onAcknowledge).toHaveBeenCalledOnce()
    expect(onDiscard).not.toHaveBeenCalled()
    expect(onApprove).not.toHaveBeenCalled()
  })

  it('"Verstanden" is locked while saving', async () => {
    const { user, onAcknowledge } = show(referral, { busy: true })
    const button = screen.getByRole('button', { name: 'Speichert …' })
    expect(button).toHaveAttribute('aria-disabled', 'true')
    await user.click(button)
    expect(onAcknowledge).not.toHaveBeenCalled()
  })
})

describe('new photo', () => {
  it('has a readable heading instead of the model\'s "unklar"', () => {
    show(newPhoto)
    expect(screen.getByRole('heading', { name: 'Nicht sicher erkannt' })).toBeInTheDocument()
    expect(screen.queryByText('unklar')).not.toBeInTheDocument()
  })

  it('several items get their own heading', () => {
    show({
      ...newPhoto,
      recognition: { ...newPhoto.recognition, confidence: 'high', multiple_items: true },
      check: {
        status: 'new_photo',
        reason: 'Auf dem Foto sind mehrere Gegenstände. Bitte nur einen pro Foto.',
        rule: 'multiple_items',
      },
    })
    expect(screen.getByRole('heading', { name: 'Mehrere Gegenstände' })).toBeInTheDocument()
  })

  it('asks for a new photo or a description, or lets the user cancel', async () => {
    const { user, onNewPhoto, onDescribe, onCancel } = show(newPhoto)
    expect(region('Nicht sicher erkannt')).toHaveTextContent('neues Foto')
    expect(screen.getAllByRole('button').map((b) => b.textContent)).toEqual([
      'Neues Foto',
      'Beschreiben',
      'Abbrechen',
    ])
    await user.click(screen.getByRole('button', { name: 'Neues Foto' }))
    await user.click(screen.getByRole('button', { name: 'Beschreiben' }))
    await user.click(screen.getByRole('button', { name: 'Abbrechen' }))
    expect(onNewPhoto).toHaveBeenCalledOnce()
    expect(onDescribe).toHaveBeenCalledOnce()
    expect(onCancel).toHaveBeenCalledOnce()
  })
})

describe('confirmation needed', () => {
  it('shows the proposal with citation and asks what the photo cannot show', () => {
    show(confirmation)
    const result = region('Glühbirne')
    expect(result).toHaveTextContent('Entsorgen über Restmülltonne')
    expect(result).toHaveTextContent('Glühlampen: Restmülltonne')
    expect(result).toHaveTextContent('Ist es eine Glühbirne, keine LED- oder Energiesparlampe?')
  })

  it('"Ja, freigeben" approves, "Nein" discards', async () => {
    const { user, onApprove, onDiscard } = show(confirmation)
    await user.click(screen.getByRole('button', { name: 'Ja, freigeben' }))
    await user.click(screen.getByRole('button', { name: 'Nein' }))
    expect(onApprove).toHaveBeenCalledOnce()
    expect(onDiscard).toHaveBeenCalledOnce()
  })

  it('is locked while saving', async () => {
    const { user, onApprove } = show(confirmation, { busy: true })
    await user.click(screen.getByRole('button', { name: 'Speichert …' }))
    expect(onApprove).not.toHaveBeenCalled()
  })
})
