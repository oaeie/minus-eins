import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { EXAMPLES } from './api/mock'
import type { Analysis } from './api/types'
import { Result } from './Result'

const [approval, referral, newPhoto] = EXAMPLES as [Analysis, Analysis, Analysis]

function show(analysis: Analysis) {
  const handlers = { onApprove: vi.fn(), onDiscard: vi.fn(), onNewPhoto: vi.fn() }
  render(<Result analysis={analysis} {...handlers} />)
  return { user: userEvent.setup(), ...handlers }
}

describe('approval possible', () => {
  it('shows item, action, route, reasoning and citation with source', () => {
    show(approval)
    const result = screen.getByRole('region', { name: 'Ergebnis' })
    expect(within(result).getByRole('heading', { name: 'Toaster' })).toBeInTheDocument()
    expect(result).toHaveTextContent('Entsorgen über Wertstoffhof')
    expect(result).toHaveTextContent('Kleine Elektrogeräte nimmt der Wertstoffhof an.')
    expect(result).toHaveTextContent('Elektrokleingeräte: Wertstoffhof')
    expect(result).toHaveTextContent('Quelle: Abfall-ABC')
  })

  it('approve and discard call their handlers', async () => {
    const { user, onApprove, onDiscard, onNewPhoto } = show(approval)
    await user.click(screen.getByRole('button', { name: 'Freigeben' }))
    await user.click(screen.getByRole('button', { name: 'Verwerfen' }))
    expect(onApprove).toHaveBeenCalledOnce()
    expect(onDiscard).toHaveBeenCalledOnce()
    expect(onNewPhoto).not.toHaveBeenCalled()
  })

  it('selling needs neither route nor citation', () => {
    show({
      ...approval,
      proposal: { action: 'sell', disposal_route: null, citation: null, reasoning: 'Gut erhalten.' },
      check: { status: 'approval_possible', reason: 'Verkaufen ist möglich.', rule: null },
    })
    const result = screen.getByRole('region', { name: 'Ergebnis' })
    expect(within(result).getByText('Verkaufen')).toBeInTheDocument()
    expect(result).not.toHaveTextContent('über')
    expect(result.querySelector('blockquote')).toBeNull()
  })
})

describe('referral', () => {
  it('shows the reason as an alert and never offers approval', () => {
    show(referral)
    expect(screen.getByRole('alert')).toHaveTextContent('Abfallberatung')
    expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
  })

  it('hides the proposed route, because the check rejected it', () => {
    show(referral)
    expect(screen.getByRole('region', { name: 'Ergebnis' })).not.toHaveTextContent(
      'Restmülltonne',
    )
  })

  it('"Verstanden" discards', async () => {
    const { user, onDiscard, onApprove } = show(referral)
    await user.click(screen.getByRole('button', { name: 'Verstanden' }))
    expect(onDiscard).toHaveBeenCalledOnce()
    expect(onApprove).not.toHaveBeenCalled()
  })
})

describe('new photo', () => {
  it('asks for a new photo and offers nothing else', async () => {
    const { user, onNewPhoto } = show(newPhoto)
    expect(screen.getByRole('alert')).toHaveTextContent('neues Foto')
    expect(screen.getAllByRole('button')).toHaveLength(1)
    await user.click(screen.getByRole('button', { name: 'Neues Foto' }))
    expect(onNewPhoto).toHaveBeenCalledOnce()
  })
})
