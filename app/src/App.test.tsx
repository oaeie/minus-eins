import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import App from './App'
import { BEISPIELE, handlers } from './api/attrappe'
import type { Analyse, Entscheidung } from './api/typen'
import { server } from './test/setup'

// Im Test gibt es kein Canvas: Das Foto wird unverändert weitergegeben.
const vorbereiten = async (foto: Blob) => foto

function nur(analyse: Analyse) {
  server.use(...handlers([analyse]))
}

async function fotoWaehlen() {
  const nutzer = userEvent.setup()
  render(<App vorbereiten={vorbereiten} />)
  const datei = new File(['x'], 'foto.jpg', { type: 'image/jpeg' })
  await nutzer.upload(screen.getByLabelText('Foto machen'), datei)
  return nutzer
}

const [freigabe, verweis, neuesFoto] = BEISPIELE as [Analyse, Analyse, Analyse]

it('zeigt Vorschlag mit Textstelle und zählt nach der Freigabe hoch', async () => {
  nur(freigabe)
  const entscheidungen: Entscheidung[] = []
  server.use(
    http.post('/api/entscheidung', async ({ request }) => {
      entscheidungen.push((await request.json()) as Entscheidung)
      return new HttpResponse(null, { status: 204 })
    }),
  )

  const nutzer = await fotoWaehlen()

  expect(await screen.findByRole('heading', { name: 'Toaster' })).toBeInTheDocument()
  expect(screen.getByText(/über Wertstoffhof/)).toBeInTheDocument()
  expect(screen.getByText(/Elektrokleingeräte: Wertstoffhof/)).toBeInTheDocument()
  expect(screen.getByLabelText('Gegenstände weg')).toHaveTextContent('0 weg')

  await nutzer.click(screen.getByRole('button', { name: 'Freigeben' }))

  expect(await screen.findByLabelText('Gegenstände weg')).toHaveTextContent('1 weg')
  expect(entscheidungen).toEqual([{ id: 'beispiel-freigabe', freigegeben: true }])
})

it('verwerfen zählt nicht hoch', async () => {
  nur(freigabe)
  const nutzer = await fotoWaehlen()
  await nutzer.click(await screen.findByRole('button', { name: 'Verwerfen' }))
  expect(await screen.findByLabelText('Gegenstände weg')).toHaveTextContent('0 weg')
})

it('bei Verweis gibt es keine Freigabe', async () => {
  nur(verweis)
  await fotoWaehlen()
  expect(await screen.findByRole('alert')).toHaveTextContent(/Abfallberatung/)
  expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
})

it('bei unsicherer Erkennung wird ein neues Foto verlangt', async () => {
  nur(neuesFoto)
  await fotoWaehlen()
  expect(await screen.findByRole('button', { name: 'Neues Foto' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
})

it('zeigt einen Fehler, wenn das Backend nicht antwortet', async () => {
  server.use(http.post('/api/upload-ziel', () => new HttpResponse(null, { status: 503 })))
  await fotoWaehlen()
  expect(await screen.findByRole('alert')).toHaveTextContent(/503/)
})
