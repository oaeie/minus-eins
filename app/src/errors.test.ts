import { AnalysisFailed, AnalysisInterrupted, BackendError, PhotoError, userMessage } from './errors'

describe('userMessage', () => {
  it.each([429, 503])('a busy backend (%i) means: try again later', (status) => {
    expect(userMessage(new BackendError(status, 'x'))).toMatch(/viel los/)
  })

  it('no connection at all', () => {
    expect(userMessage(new TypeError('Failed to fetch'))).toMatch(/Keine Verbindung/)
  })

  it('an unreadable photo', () => {
    expect(userMessage(new PhotoError('x'))).toMatch(/Foto lässt sich nicht öffnen/)
  })

  it('a retryable failed analysis means: try again later', () => {
    expect(userMessage(new AnalysisFailed('Throttling', true))).toMatch(/viel los/)
  })

  it('a paused analysis names the cost limit, not an error', () => {
    expect(userMessage(new AnalysisFailed('paused', false))).toMatch(/Kostengrenze/)
  })

  it('a final failed analysis gets the general message', () => {
    expect(userMessage(new AnalysisFailed('Validation', false))).toMatch(/schiefgegangen/)
  })

  it('an interrupted analysis promises no new photo is needed', () => {
    expect(userMessage(new AnalysisInterrupted('a-1'))).toMatch(/ohne neues Foto/)
  })

  it('the browser being offline counts as no connection', () => {
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
    expect(userMessage(new Error('whatever'))).toMatch(/Keine Verbindung/)
  })

  it.each([new BackendError(500, 'Backend antwortet mit 500'), new Error('Error: boom'), 'text'])(
    'anything else gets a general message without technical details',
    (error) => {
      const message = userMessage(error)
      expect(message).toBe('Da ist etwas schiefgegangen. Bitte nochmal versuchen.')
    },
  )
})
