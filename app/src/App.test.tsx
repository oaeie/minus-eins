import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import App from './App'
import { EXAMPLES, handlers } from './api/mock'
import type { Analysis, Decision } from './api/types'
import { server } from './test/setup'

// There is no canvas in tests: the photo is passed on unchanged.
const prepare = async (photo: Blob) => photo

function only(analysis: Analysis) {
  server.use(...handlers([analysis]))
}

async function selectPhoto() {
  const user = userEvent.setup()
  render(<App prepare={prepare} />)
  const file = new File(['x'], 'photo.jpg', { type: 'image/jpeg' })
  await user.upload(screen.getByLabelText('Foto machen'), file)
  return user
}

const [approval, referral, newPhoto] = EXAMPLES as [Analysis, Analysis, Analysis]

it('shows the proposal with citation and counts up after approval', async () => {
  only(approval)
  const decisions: Decision[] = []
  server.use(
    http.post('/api/decision', async ({ request }) => {
      decisions.push((await request.json()) as Decision)
      return new HttpResponse(null, { status: 204 })
    }),
  )

  const user = await selectPhoto()

  expect(await screen.findByRole('heading', { name: 'Toaster' })).toBeInTheDocument()
  expect(screen.getByText(/über Wertstoffhof/)).toBeInTheDocument()
  expect(screen.getByText(/Elektrokleingeräte: Wertstoffhof/)).toBeInTheDocument()
  expect(screen.getByLabelText('Gegenstände weg')).toHaveTextContent('0 weg')

  await user.click(screen.getByRole('button', { name: 'Freigeben' }))

  expect(await screen.findByLabelText('Gegenstände weg')).toHaveTextContent('1 weg')
  expect(decisions).toEqual([{ id: 'example-approval', approved: true }])
})

it('discarding does not count up', async () => {
  only(approval)
  const user = await selectPhoto()
  await user.click(await screen.findByRole('button', { name: 'Verwerfen' }))
  expect(await screen.findByLabelText('Gegenstände weg')).toHaveTextContent('0 weg')
})

it('a referral offers no approval', async () => {
  only(referral)
  await selectPhoto()
  expect(await screen.findByRole('alert')).toHaveTextContent(/Abfallberatung/)
  expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
})

it('an uncertain recognition asks for a new photo', async () => {
  only(newPhoto)
  await selectPhoto()
  expect(await screen.findByRole('button', { name: 'Neues Foto' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
})

it('shows an error when the backend does not answer', async () => {
  server.use(http.post('/api/upload-target', () => new HttpResponse(null, { status: 503 })))
  await selectPhoto()
  expect(await screen.findByRole('alert')).toHaveTextContent(/503/)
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
  expect(await screen.findByText('Wird erkannt …')).toBeInTheDocument()
  expect(screen.queryByText('Foto machen')).not.toBeInTheDocument()
  answer?.()
  expect(await screen.findByRole('heading', { name: 'Toaster' })).toBeInTheDocument()
})

it('starts the counter from what was stored before', async () => {
  localStorage.setItem('minus-eins.gone', '7')
  only(approval)
  const user = await selectPhoto()
  expect(screen.getByLabelText('Gegenstände weg')).toHaveTextContent('7 weg')
  await user.click(await screen.findByRole('button', { name: 'Freigeben' }))
  expect(await screen.findByLabelText('Gegenstände weg')).toHaveTextContent('8 weg')
  expect(localStorage.getItem('minus-eins.gone')).toBe('8')
})

it('does not count when sending the approval fails', async () => {
  only(approval)
  server.use(http.post('/api/decision', () => new HttpResponse(null, { status: 500 })))
  const user = await selectPhoto()
  await user.click(await screen.findByRole('button', { name: 'Freigeben' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(/500/)
  expect(screen.getByLabelText('Gegenstände weg')).toHaveTextContent('0 weg')
  expect(localStorage.getItem('minus-eins.gone')).toBeNull()
})

it('"Zurück" after an error leads to the start', async () => {
  server.use(http.post('/api/upload-target', () => new HttpResponse(null, { status: 503 })))
  const user = await selectPhoto()
  await user.click(await screen.findByRole('button', { name: 'Zurück' }))
  expect(screen.getByText('Foto machen')).toBeInTheDocument()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

it('"Neues Foto" opens the camera again', async () => {
  only(newPhoto)
  const click = vi.spyOn(HTMLInputElement.prototype, 'click')
  const user = await selectPhoto()
  await user.click(await screen.findByRole('button', { name: 'Neues Foto' }))
  expect(click).toHaveBeenCalledOnce()
  expect(screen.getByText('Foto machen')).toBeInTheDocument()
  click.mockRestore()
})

it('the camera input asks for the rear camera and images only', () => {
  render(<App prepare={prepare} />)
  const input = screen.getByLabelText('Foto machen')
  expect(input).toHaveAttribute('accept', 'image/*')
  expect(input).toHaveAttribute('capture', 'environment')
})
