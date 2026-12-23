import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import App from './App'
import { EXAMPLES, handlers } from './api/mock'
import type { Analysis, Decision } from './api/types'
import { PhotoError } from './errors'
import { server } from './test/setup'

// There is no canvas in tests: the photo is passed on unchanged.
const prepare = async (photo: Blob) => photo

function only(analysis: Analysis) {
  server.use(...handlers([analysis]))
}

function counter(count: number) {
  return screen.getByText(`${count} Gegenstände weg`)
}

async function selectPhoto(options: { prepare?: (photo: Blob) => Promise<Blob> } = {}) {
  const user = userEvent.setup()
  render(<App prepare={options.prepare ?? prepare} />)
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

const [approval, referral, newPhoto] = EXAMPLES as [Analysis, Analysis, Analysis]

it('shows the proposal with citation and counts up after approval', async () => {
  only(approval)
  const decisions = recordDecisions()

  const user = await selectPhoto()

  expect(await screen.findByRole('heading', { name: 'Toaster' })).toBeInTheDocument()
  expect(screen.getByText(/über Wertstoffhof/)).toBeInTheDocument()
  expect(screen.getByText(/Elektrokleingeräte: Wertstoffhof/)).toBeInTheDocument()
  expect(counter(0)).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Freigeben' }))

  expect(await screen.findByText('1 Gegenstände weg')).toBeInTheDocument()
  expect(screen.getByRole('status')).toHaveTextContent('Freigegeben. 1 Gegenstände weg.')
  expect(decisions).toEqual([{ id: 'example-approval', approved: true }])
})

it('discarding does not count up', async () => {
  only(approval)
  const user = await selectPhoto()
  await user.click(await screen.findByRole('button', { name: 'Verwerfen' }))
  expect(await screen.findByRole('status')).toHaveTextContent('Verworfen.')
  expect(counter(0)).toBeInTheDocument()
})

it('a referral offers no approval', async () => {
  only(referral)
  await selectPhoto()
  expect(await screen.findByText(/Abfallberatung/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
})

it('an uncertain recognition asks for a new photo', async () => {
  only(newPhoto)
  await selectPhoto()
  expect(await screen.findByRole('button', { name: 'Neues Foto' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
})

it('moves the focus to the result, so screen readers start there', async () => {
  only(approval)
  await selectPhoto()
  expect(await screen.findByRole('heading', { name: 'Toaster' })).toHaveFocus()
})

it('a double tap approves and counts only once', async () => {
  only(approval)
  let answer: (() => void) | undefined
  const decisions: Decision[] = []
  server.use(
    http.post('/api/decision', async ({ request }) => {
      decisions.push((await request.json()) as Decision)
      await new Promise<void>((resolve) => (answer = resolve))
      return new HttpResponse(null, { status: 204 })
    }),
  )
  const user = await selectPhoto()
  const approve = await screen.findByRole('button', { name: 'Freigeben' })

  await user.dblClick(approve)
  expect(screen.getByRole('button', { name: 'Wird gespeichert …' })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Verwerfen' })).toBeDisabled()

  answer?.()
  expect(await screen.findByText('1 Gegenstände weg')).toBeInTheDocument()
  expect(decisions).toHaveLength(1)
})

it('shows a loading state while the photo is analyzed', async () => {
  let answer: (() => void) | undefined
  server.use(
    http.post('/api/analysis', async () => {
      await new Promise<void>((resolve) => (answer = resolve))
      return HttpResponse.json(approval)
    }),
  )
  await selectPhoto()
  expect(await screen.findByRole('status')).toHaveTextContent('Wird erkannt …')
  expect(screen.queryByRole('button', { name: 'Foto machen' })).not.toBeInTheDocument()
  answer?.()
  expect(await screen.findByRole('heading', { name: 'Toaster' })).toBeInTheDocument()
})

it('starts the counter from what was stored before', async () => {
  localStorage.setItem('minus-eins.gone', '7')
  only(approval)
  const user = await selectPhoto()
  expect(counter(7)).toBeInTheDocument()
  await user.click(await screen.findByRole('button', { name: 'Freigeben' }))
  expect(await screen.findByText('8 Gegenstände weg')).toBeInTheDocument()
  expect(localStorage.getItem('minus-eins.gone')).toBe('8')
})

it.each(['kaputt', '-3', 'NaN'])('a broken stored counter %s starts at 0', (stored) => {
  localStorage.setItem('minus-eins.gone', stored)
  render(<App prepare={prepare} />)
  expect(counter(0)).toBeInTheDocument()
})

it('a failed approval keeps the result and does not count', async () => {
  only(approval)
  server.use(http.post('/api/decision', () => new HttpResponse(null, { status: 500 })))
  const user = await selectPhoto()
  await user.click(await screen.findByRole('button', { name: 'Freigeben' }))
  expect(await screen.findByText('Nicht gespeichert. Bitte nochmal tippen.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Freigeben' })).toBeEnabled()
  expect(counter(0)).toBeInTheDocument()
  expect(localStorage.getItem('minus-eins.gone')).toBeNull()
})

it('a busy backend gets a plain message and a retry with the same photo', async () => {
  let attempts = 0
  server.use(
    http.post('/api/analysis', () => {
      attempts += 1
      return attempts === 1
        ? new HttpResponse(null, { status: 503 })
        : HttpResponse.json(approval)
    }),
  )
  const user = await selectPhoto()

  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent('Gerade ist viel los. Bitte in einer Minute nochmal versuchen.')
  expect(alert).not.toHaveTextContent('503')
  expect(screen.getByRole('button', { name: 'Nochmal versuchen' })).toHaveFocus()

  await user.click(screen.getByRole('button', { name: 'Nochmal versuchen' }))
  expect(await screen.findByRole('heading', { name: 'Toaster' })).toBeInTheDocument()
  expect(attempts).toBe(2)
})

it('without a connection it says so', async () => {
  server.use(http.post('/api/upload-target', () => HttpResponse.error()))
  await selectPhoto()
  expect(await screen.findByRole('alert')).toHaveTextContent('Keine Verbindung.')
})

it('an unreadable photo asks for a camera photo and offers no retry', async () => {
  await selectPhoto({
    prepare: async () => {
      throw new PhotoError('Foto konnte nicht gelesen werden')
    },
  })
  expect(await screen.findByRole('alert')).toHaveTextContent('Dieses Foto kann ich nicht öffnen.')
  expect(screen.queryByRole('button', { name: 'Nochmal versuchen' })).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Neues Foto' })).toHaveFocus()
})

it('"Neues Foto" opens the camera again and focus returns to the photo button', async () => {
  only(newPhoto)
  const click = vi.spyOn(HTMLInputElement.prototype, 'click')
  const user = await selectPhoto()
  await user.click(await screen.findByRole('button', { name: 'Neues Foto' }))
  expect(click).toHaveBeenCalledOnce()
  await waitFor(() => expect(screen.getByRole('button', { name: 'Foto machen' })).toHaveFocus())
  click.mockRestore()
})

it('"Foto machen" is a real button that opens the camera input', async () => {
  const click = vi.spyOn(HTMLInputElement.prototype, 'click')
  const user = userEvent.setup()
  render(<App prepare={prepare} />)
  await user.tab()
  expect(screen.getByRole('button', { name: 'Foto machen' })).toHaveFocus()
  await user.keyboard('{Enter}')
  expect(click).toHaveBeenCalledOnce()
  click.mockRestore()
})

it('the camera input asks for the rear camera and images only', () => {
  render(<App prepare={prepare} />)
  const input = screen.getByLabelText('Foto machen')
  expect(input).toHaveAttribute('accept', 'image/*')
  expect(input).toHaveAttribute('capture', 'environment')
})
