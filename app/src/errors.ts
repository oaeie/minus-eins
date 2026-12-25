// Error kinds the app can tell apart, and what the user reads for each.
// Technical details go to the console, never on screen.

export class BackendError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'BackendError'
    this.status = status
  }
}

export class PhotoError extends Error {
  constructor(message: string, options?: ErrorOptions) {
    super(message, options)
    this.name = 'PhotoError'
  }
}

// The analysis was started, but the answer did not arrive (connection lost, took too long).
// It keeps running on the server: trying again asks for it by id, without a new upload.
export class AnalysisInterrupted extends Error {
  readonly id: string

  constructor(id: string, options?: ErrorOptions) {
    super(`Analyse ${id} unterbrochen`, options)
    this.name = 'AnalysisInterrupted'
    this.id = id
  }
}

// The server finished the analysis with an error.
export class AnalysisFailed extends Error {
  readonly code: string
  readonly retryable: boolean

  constructor(code: string, retryable: boolean) {
    super(`Analyse fehlgeschlagen: ${code}`)
    this.name = 'AnalysisFailed'
    this.code = code
    this.retryable = retryable
  }
}

export function userMessage(error: unknown): string {
  if (error instanceof PhotoError) {
    return 'Dieses Foto lässt sich nicht öffnen. Bitte direkt mit der Kamera aufnehmen.'
  }
  if (error instanceof AnalysisInterrupted) {
    return 'Die Antwort ist nicht angekommen. „Nochmal versuchen“ fragt erneut nach, ohne neues Foto.'
  }
  // The cost brake stopped the analysis (see src/minus_eins/api.py, PAUSED).
  if (error instanceof AnalysisFailed && error.code === 'paused') {
    return 'Die Analyse ist gerade pausiert, weil die Kostengrenze erreicht ist. Bitte später nochmal versuchen.'
  }
  const busy =
    (error instanceof BackendError && (error.status === 429 || error.status === 503)) ||
    (error instanceof AnalysisFailed && error.retryable)
  if (busy) {
    return 'Gerade ist viel los. Bitte in einer Minute nochmal versuchen.'
  }
  // fetch rejects with a TypeError when there is no connection at all.
  if (error instanceof TypeError || (typeof navigator !== 'undefined' && !navigator.onLine)) {
    return 'Keine Verbindung. Prüfe dein Netz und versuch es nochmal.'
  }
  return 'Da ist etwas schiefgegangen. Bitte nochmal versuchen.'
}
