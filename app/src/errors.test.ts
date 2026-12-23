import { BackendError, PhotoError, userMessage } from './errors'

describe('userMessage', () => {
  it.each([429, 503])('a busy backend (%i) means: try again later', (status) => {
    expect(userMessage(new BackendError(status, 'x'))).toMatch(/viel los/)
  })

  it('no connection at all', () => {
    expect(userMessage(new TypeError('Failed to fetch'))).toMatch(/Keine Verbindung/)
  })

  it('an unreadable photo', () => {
    expect(userMessage(new PhotoError('x'))).toMatch(/Foto kann ich nicht öffnen/)
  })

  it.each([new BackendError(500, 'Backend antwortet mit 500'), new Error('Error: boom'), 'text'])(
    'anything else gets a general message without technical details',
    (error) => {
      const message = userMessage(error)
      expect(message).toBe('Da ist etwas schiefgegangen. Bitte nochmal versuchen.')
    },
  )
})
