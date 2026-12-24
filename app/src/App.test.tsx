import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import App from './App'
import { EXAMPLES, handlers } from './api/mock'
import type { Analysis, Decision } from './api/types'
import { PhotoError } from './errors'
import schema from './api/schema.json' with { type: 'json' }
import { DESCRIPTION_MAX } from './labels'
import { server, testBackend } from './test/setup'

// There is no canvas in tests: the photo is passed on unchanged.
const prepare = async (photo: Blob) => photo

function only(analysis: Analysis) {
  server.use(...handlers([analysis]))
}

function counter(text: string) {
  return screen.getByText(text, { selector: '.visually-hidden' })
}

function show(options: { prepare?: (photo: Blob) => Promise<Blob> } = {}) {
  render(<App backend={testBackend()} prepare={options.prepare ?? prepare} />)
}

async function selectPhoto(options: { prepare?: (photo: Blob) => Promise<Blob> } = {}) {
  const user = userEvent.setup()
  show(options)
  const file = new File(['x'], 'photo.jpg', { type: 'image/jpeg' })
  await user.upload(screen.getByLabelText('Foto machen'), file)
  return user
}

function recordDecisions(): Decision[] {
  const decisions: Decision[] = []
  server.use(
    http.post('/api/decision', async ({ request }) => {
      decisions.push((await request.json()) as Decision)
      return new HttpResponse(null, { status: 204 })
    }),
  )
  return decisions
}

// Holds a request until the test lets it go. The gate exists before the request arrives.
function gate() {
  let resolve = () => {}
  const promise = new Promise<void>((done) => (resolve = done))
  return { promise, resolve }
}

const [approval, referral, newPhoto, confirmation] = EXAMPLES as [
  Analysis,
  Analysis,
  Analysis,
  Analysis,
]

it('shows the proposal with citation and counts up after approval', async () => {
  only(approval)
  const decisions = recordDecisions()

  const user = await selectPhoto()

  expect(await screen.findByRole('heading', { name: 'Toaster' })).toBeInTheDocument()
  expect(screen.getByText(/über Wertstoffhof/)).toBeInTheDocument()
  expect(screen.getByText(/Elektrokleingeräte: Wertstoffhof/)).toBeInTheDocument()
  expect(counter('0 Gegenstände weg')).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Freigeben' }))

  expect(await screen.findByText('1 Gegenstand weg')).toBeInTheDocument()
  expect(screen.getByRole('status')).toHaveTextContent('Freigegeben. 1 Gegenstand weg.')
  expect(decisions).toEqual([{ id: 'example-approval', approved: true }])
})

it('discarding does not count up', async () => {
  only(approval)
  const user = await selectPhoto()
  await user.click(await screen.findByRole('button', { name: 'Verwerfen' }))
  expect(await screen.findByRole('status')).toHaveTextContent('Verworfen.')
  expect(counter('0 Gegenstände weg')).toBeInTheDocument()
})

it('a referral offers no approval and is acknowledged, not discarded', async () => {
  only(referral)
  const decisions = recordDecisions()
  const user = await selectPhoto()
  expect(await screen.findByText(/Abfallberatung nachfragen/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Verstanden' }))
  expect(await screen.findByRole('status')).toHaveTextContent('Erledigt.')
  expect(decisions).toEqual([{ id: 'example-referral', approved: false }])
})

it('an uncertain recognition asks for a new photo, or lets the user cancel', async () => {
  only(newPhoto)
  const user = await selectPhoto()
  expect(await screen.findByRole('button', { name: 'Neues Foto' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Abbrechen' }))
  expect(screen.getByRole('button', { name: 'Foto machen' })).toHaveFocus()
})

it('moves the focus to the result, so screen readers start there', async () => {
  only(approval)
  await selectPhoto()
  expect(await screen.findByRole('heading', { name: 'Toaster' })).toHaveFocus()
})

it.each([
  ['approval', approval, 'Freigeben'],
  ['referral', referral, 'Verstanden'],
])('a double tap on %s sends one decision and keeps the focus', async (_, analysis, label) => {
  only(analysis)
  const held = gate()
  const decisions: Decision[] = []
  server.use(
    http.post('/api/decision', async ({ request }) => {
      decisions.push((await request.json()) as Decision)
      await held.promise
      return new HttpResponse(null, { status: 204 })
    }),
  )
  const user = await selectPhoto()
  const button = await screen.findByRole('button', { name: label })

  await user.dblClick(button)
  const locked = screen.getByRole('button', { name: 'Speichert …' })
  expect(locked).toHaveAttribute('aria-disabled', 'true')
  expect(locked).toHaveFocus() // `disabled` would have dropped it to the page
  expect(screen.getByRole('status')).toHaveTextContent('Speichert …')

  held.resolve()
  await screen.findByRole('button', { name: 'Foto machen' })
  expect(decisions).toHaveLength(1)
})

it('shows a focused loading state while the photo is analyzed', async () => {
  const held = gate()
  server.use(
    http.post('/api/analysis', async () => {
      await held.promise
      return HttpResponse.json({ id: approval.id })
    }),
  )
  await selectPhoto()
  expect(await screen.findByText('Wird erkannt …')).toHaveFocus()
  expect(screen.queryByRole('button', { name: 'Foto machen' })).not.toBeInTheDocument()
  held.resolve()
  expect(await screen.findByRole('heading', { name: 'Toaster' })).toBeInTheDocument()
})

it('starts the counter from what was stored before', async () => {
  localStorage.setItem('minus-eins.gone', '7')
  only(approval)
  const user = await selectPhoto()
  expect(counter('7 Gegenstände weg')).toBeInTheDocument()
  await user.click(await screen.findByRole('button', { name: 'Freigeben' }))
  expect(await screen.findByText('8 Gegenstände weg')).toBeInTheDocument()
  expect(localStorage.getItem('minus-eins.gone')).toBe('8')
})

it.each(['kaputt', '-3', 'NaN', 'Infinity'])('a broken stored counter %s starts at 0', (stored) => {
  localStorage.setItem('minus-eins.gone', stored)
  show()
  expect(counter('0 Gegenstände weg')).toBeInTheDocument()
})

it('a failed approval keeps the result, says so out loud and does not count', async () => {
  only(approval)
  server.use(http.post('/api/decision', () => new HttpResponse(null, { status: 500 })))
  const user = await selectPhoto()
  await user.click(await screen.findByRole('button', { name: 'Freigeben' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Nicht gespeichert. Bitte nochmal tippen.',
  )
  expect(screen.getByRole('button', { name: 'Freigeben' })).not.toHaveAttribute('aria-disabled')
  expect(counter('0 Gegenstände weg')).toBeInTheDocument()
  expect(localStorage.getItem('minus-eins.gone')).toBeNull()
})

function errorCard() {
  return screen.findByRole('region', { name: 'Das hat nicht geklappt' })
}

it('a busy backend gets a plain message and a retry with the same photo', async () => {
  let starts = 0
  server.use(
    http.post('/api/analysis', () => {
      starts += 1
      return starts === 1
        ? new HttpResponse(null, { status: 503 })
        : HttpResponse.json({ id: approval.id })
    }),
  )
  const user = await selectPhoto()

  const card = await errorCard()
  expect(card).toHaveAccessibleDescription(
    'Gerade ist viel los. Bitte in einer Minute nochmal versuchen.',
  )
  expect(card).not.toHaveTextContent('503')
  expect(card).toHaveFocus()
  expect(screen.getByRole('status')).toHaveTextContent('')

  await user.click(screen.getByRole('button', { name: 'Nochmal versuchen' }))
  expect(await screen.findByRole('heading', { name: 'Toaster' })).toBeInTheDocument()
  expect(starts).toBe(2)
})

it('an interrupted analysis is asked for again, without a new upload', async () => {
  let uploads = 0
  let polls = 0
  server.use(
    http.post('/api/upload-target', () => {
      uploads += 1
      return HttpResponse.json({ url: '/mock/upload', fields: {}, upload_id: 'u' })
    }),
    http.post('/api/analysis', () => HttpResponse.json({ id: approval.id })),
    http.get('/api/analysis/:id', () => {
      polls += 1
      return polls === 1
        ? HttpResponse.error()
        : HttpResponse.json({ id: approval.id, status: 'done', analysis: approval })
    }),
  )
  const user = await selectPhoto()
  expect(await errorCard()).toHaveTextContent('nicht angekommen')
  await user.click(screen.getByRole('button', { name: 'Nochmal versuchen' }))
  expect(await screen.findByRole('heading', { name: 'Toaster' })).toBeInTheDocument()
  expect(uploads).toBe(1)
})

it('without a connection it says so', async () => {
  server.use(http.post('/api/upload-target', () => HttpResponse.error()))
  await selectPhoto()
  expect(await errorCard()).toHaveTextContent('Keine Verbindung.')
})

it('an unreadable photo asks for a camera photo and offers no retry', async () => {
  await selectPhoto({
    prepare: async () => {
      throw new PhotoError('Foto konnte nicht gelesen werden')
    },
  })
  const card = await errorCard()
  expect(card).toHaveTextContent('Dieses Foto lässt sich nicht öffnen.')
  expect(screen.queryByRole('button', { name: 'Nochmal versuchen' })).not.toBeInTheDocument()
  expect(card).toHaveFocus()
})

it('"Neues Foto" opens the camera again and focus returns to the photo button', async () => {
  only(newPhoto)
  const click = vi.spyOn(HTMLInputElement.prototype, 'click')
  const user = await selectPhoto()
  await user.click(await screen.findByRole('button', { name: 'Neues Foto' }))
  expect(click).toHaveBeenCalledOnce()
  await waitFor(() => expect(screen.getByRole('button', { name: 'Foto machen' })).toHaveFocus())
})

it('"Foto machen" is a real button that opens the camera input', async () => {
  const click = vi.spyOn(HTMLInputElement.prototype, 'click')
  const user = userEvent.setup()
  show()
  await user.tab()
  expect(screen.getByRole('button', { name: 'Foto machen' })).toHaveFocus()
  await user.keyboard('{Enter}')
  expect(click).toHaveBeenCalledOnce()
})

it('the start screen says what the app does', () => {
  show()
  expect(screen.getByText(/verkaufen, spenden oder richtig entsorgen/)).toBeInTheDocument()
})

it('the camera input asks for the rear camera and images only', () => {
  show()
  const input = screen.getByLabelText('Foto machen')
  expect(input).toHaveAttribute('accept', 'image/*')
  expect(input).toHaveAttribute('capture', 'environment')
})

it('after an approval the start screen shows it: "Weg damit"', async () => {
  only(approval)
  const user = await selectPhoto()
  await user.click(await screen.findByRole('button', { name: 'Freigeben' }))
  expect(await screen.findByText(/Weg damit!/)).toHaveTextContent(
    'Weg damit! Freigegeben. 1 Gegenstand weg.',
  )
})

it('discarding shows no "Weg damit"', async () => {
  only(approval)
  const user = await selectPhoto()
  await user.click(await screen.findByRole('button', { name: 'Verwerfen' }))
  await screen.findByRole('button', { name: 'Foto machen' })
  expect(screen.queryByText(/Weg damit!/)).not.toBeInTheDocument()
})

it('a bin the city allows under a condition needs a yes from the user', async () => {
  only(confirmation)
  const decisions = recordDecisions()
  const user = await selectPhoto()
  expect(await screen.findByText(/keine LED- oder Energiesparlampe/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Ja, freigeben' }))
  expect(await screen.findByText('1 Gegenstand weg')).toBeInTheDocument()
  expect(decisions).toEqual([{ id: 'example-confirmation', approved: true }])
})

describe('description instead of a photo', () => {
  it('sends the typed text and shows the result', async () => {
    let started: unknown
    server.use(
      http.post('/api/analysis', async ({ request }) => {
        started = await request.json()
        return HttpResponse.json({ id: approval.id })
      }),
    )
    const user = userEvent.setup()
    show()
    await user.click(screen.getByRole('button', { name: 'Beschreiben' }))
    const field = screen.getByRole('textbox', { name: 'Was willst du loswerden?' })
    expect(field).toHaveFocus()
    await user.type(field, '  alter Toaster  {Enter}')
    expect(await screen.findByRole('heading', { name: 'Toaster' })).toBeInTheDocument()
    expect(started).toEqual({ description: 'alter Toaster' })
  })

  it('an empty description is not sent', async () => {
    let starts = 0
    server.use(
      http.post('/api/analysis', () => {
        starts += 1
        return HttpResponse.json({ id: approval.id })
      }),
    )
    const user = userEvent.setup()
    show()
    await user.click(screen.getByRole('button', { name: 'Beschreiben' }))
    await user.click(screen.getByRole('button', { name: 'Vorschlag holen' }))
    expect(screen.getByRole('textbox', { name: 'Was willst du loswerden?' })).toBeInvalid()
    expect(starts).toBe(0)
  })

  it('is offered when the photo was not clear, and can be cancelled', async () => {
    only(newPhoto)
    const user = await selectPhoto()
    await user.click(await screen.findByRole('button', { name: 'Beschreiben' }))
    expect(screen.getByRole('textbox', { name: 'Was willst du loswerden?' })).toHaveFocus()
    await user.click(screen.getByRole('button', { name: 'Abbrechen' }))
    expect(screen.getByRole('button', { name: 'Foto machen' })).toHaveFocus()
  })

  it('has the same length limit as the backend', () => {
    expect(schema.$defs.AnalysisRequest.properties.description.anyOf[0]!.maxLength).toBe(
      DESCRIPTION_MAX,
    )
    show()
  })
})

it('"Aus der Galerie" opens the picker without the camera', async () => {
  const click = vi.spyOn(HTMLInputElement.prototype, 'click')
  const user = userEvent.setup()
  show()
  await user.click(screen.getByRole('button', { name: 'Aus der Galerie' }))
  expect(click).toHaveBeenCalledOnce()
  const input = click.mock.contexts[0] as HTMLInputElement
  expect(input).toHaveAttribute('aria-label', 'Foto aus der Galerie') // hidden: no a11y name
  expect(input).not.toHaveAttribute('capture')
})

it("the phone's back button returns to the start instead of leaving the app", async () => {
  only(approval)
  const before = history.length
  await selectPhoto()
  await screen.findByRole('heading', { name: 'Toaster' })
  expect(history.length).toBe(before + 1) // one entry for the whole visit, not one per screen

  history.back()

  expect(await screen.findByRole('button', { name: 'Foto machen' })).toHaveFocus()
})
