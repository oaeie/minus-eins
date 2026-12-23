import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { EXAMPLES } from './api/mock'
import type { Analysis } from './api/types'
import { WASTE_GUIDE_URL } from './labels'
import { Result } from './Result'

const [approval, referral, newPhoto] = EXAMPLES as [Analysis, Analysis, Analysis]

function show(analysis: Analysis, extra: { busy?: boolean; notice?: string } = {}) {
  const handlers = { onApprove: vi.fn(), onDiscard: vi.fn(), onNewPhoto: vi.fn() }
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
    expect(within(result).getByRole('link', { name: 'Im Abfall-ABC nachlesen' })).toHaveAttribute(
      'href',
      WASTE_GUIDE_URL,
    )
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

  it('while saving, both buttons are locked', async () => {
    const { user, onApprove } = show(approval, { busy: true })
    const approve = screen.getByRole('button', { name: 'Wird gespeichert …' })
    expect(approve).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Verwerfen' })).toBeDisabled()
    await user.click(approve)
    expect(onApprove).not.toHaveBeenCalled()
  })

  it('shows a notice when given', () => {
    show(approval, { notice: 'Nicht gespeichert. Bitte nochmal tippen.' })
    expect(screen.getByText('Nicht gespeichert. Bitte nochmal tippen.')).toBeInTheDocument()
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
    expect(within(result).getByRole('link', { name: 'Im Abfall-ABC nachlesen' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
  })

  it('hides the proposed route, because the check rejected it', () => {
    show(referral)
    expect(region('Akku')).not.toHaveTextContent('Restmülltonne')
  })

  it('"Verstanden" discards', async () => {
    const { user, onDiscard, onApprove } = show(referral)
    await user.click(screen.getByRole('button', { name: 'Verstanden' }))
    expect(onDiscard).toHaveBeenCalledOnce()
    expect(onApprove).not.toHaveBeenCalled()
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

  it('asks for a new photo and offers nothing else', async () => {
    const { user, onNewPhoto } = show(newPhoto)
    expect(region('Nicht sicher erkannt')).toHaveTextContent('neues Foto')
    expect(screen.getAllByRole('button')).toHaveLength(1)
    await user.click(screen.getByRole('button', { name: 'Neues Foto' }))
    expect(onNewPhoto).toHaveBeenCalledOnce()
  })
})
