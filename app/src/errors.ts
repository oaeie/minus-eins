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

export function userMessage(error: unknown): string {
  if (error instanceof PhotoError) {
    return 'Dieses Foto kann ich nicht öffnen. Bitte direkt mit der Kamera aufnehmen.'
  }
  if (error instanceof BackendError && (error.status === 429 || error.status === 503)) {
    return 'Gerade ist viel los. Bitte in einer Minute nochmal versuchen.'
  }
  // fetch rejects with a TypeError when there is no connection at all.
  if (error instanceof TypeError || (typeof navigator !== 'undefined' && !navigator.onLine)) {
    return 'Keine Verbindung. Prüfe dein Netz und versuch es nochmal.'
  }
  return 'Da ist etwas schiefgegangen. Bitte nochmal versuchen.'
}
