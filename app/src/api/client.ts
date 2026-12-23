import { BackendError } from '../errors'
import type { Analysis, AnalysisRequest, Decision, UploadTarget } from './types'

// All calls to the backend. During development the mock in mock.ts answers them.

export interface Backend {
  analyze(photo: Blob): Promise<Analysis>
  decide(decision: Decision): Promise<void>
}

async function json<T>(response: Response): Promise<T> {
  if (!response.ok) throw new BackendError(response.status, `Backend antwortet mit ${response.status}`)
  return (await response.json()) as T
}

export function backend(base = '/api'): Backend {
  return {
    async analyze(photo) {
      const target = await json<UploadTarget>(
        await fetch(`${base}/upload-target`, { method: 'POST' }),
      )
      const upload = await fetch(target.url, {
        method: 'PUT',
        body: await photo.arrayBuffer(), // bytes instead of a Blob: works in the browser and in tests
        headers: { 'Content-Type': 'image/jpeg' },
      })
      if (!upload.ok) throw new BackendError(upload.status, `Upload fehlgeschlagen: ${upload.status}`)
      const request: AnalysisRequest = { key: target.key }
      return json<Analysis>(
        await fetch(`${base}/analysis`, {
          method: 'POST',
          body: JSON.stringify(request),
          headers: { 'Content-Type': 'application/json' },
        }),
      )
    },
    async decide(decision) {
      const response = await fetch(`${base}/decision`, {
        method: 'POST',
        body: JSON.stringify(decision),
        headers: { 'Content-Type': 'application/json' },
      })
      if (!response.ok) {
        throw new BackendError(response.status, `Backend antwortet mit ${response.status}`)
      }
    },
  }
}
