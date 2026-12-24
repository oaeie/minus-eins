import { AnalysisFailed, AnalysisInterrupted, BackendError } from '../errors'
import type {
  Analysis,
  AnalysisRequest,
  AnalysisStarted,
  AnalysisState,
  Decision,
  UploadTarget,
} from './types'

// All calls to the backend. During development the mock in mock.ts answers them.
// The analysis runs asynchronously (API Gateway ends a request after 29 s, the agent may take
// longer): start it, then ask for its state until it is done.

export interface Backend {
  analyze(photo: Blob): Promise<Analysis>
  // Instead of a photo: what the user typed, e.g. when the camera cannot show it well.
  describe(description: string): Promise<Analysis>
  // Asks again for an analysis that was started already: no new upload, no second model call.
  resume(id: string): Promise<Analysis>
  decide(decision: Decision): Promise<void>
}

export interface Options {
  base?: string
  timeoutMs?: number // the whole wait for one analysis
  sleep?: (ms: number) => Promise<void>
  now?: () => number
  // The browser's FormData by default. Unit tests pass their own: Node's fetch cannot send
  // a jsdom file (a Vitest and jsdom mismatch); the e2e test checks the real upload.
  FormData?: typeof FormData
}

const MIN_WAIT_MS = 100
const MAX_WAIT_MS = 5000

async function json<T>(response: Response): Promise<T> {
  if (!response.ok) throw new BackendError(response.status, `Backend antwortet mit ${response.status}`)
  return (await response.json()) as T
}

const postJson = (url: string, body: unknown) =>
  fetch(url, {
    method: 'POST',
    body: JSON.stringify(body),
    headers: { 'Content-Type': 'application/json' },
  })

export function backend({
  base = '/api',
  timeoutMs = 90_000,
  sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
  now = () => Date.now(),
  FormData: Form = globalThis.FormData,
}: Options = {}): Backend {
  async function upload(photo: Blob): Promise<string> {
    const target = await json<UploadTarget>(await fetch(`${base}/upload-target`, { method: 'POST' }))
    // Presigned POST: the signed fields first, the file last, or S3 rejects the request.
    const form = new Form()
    for (const [name, value] of Object.entries(target.fields)) form.append(name, value)
    form.append('file', photo, 'photo.jpg')
    const response = await fetch(target.url, { method: 'POST', body: form })
    if (!response.ok) {
      throw new BackendError(response.status, `Upload fehlgeschlagen: ${response.status}`)
    }
    return target.upload_id
  }

  async function resume(id: string): Promise<Analysis> {
    const deadline = now() + timeoutMs
    for (;;) {
      let state: AnalysisState
      try {
        state = await json<AnalysisState>(await fetch(`${base}/analysis/${encodeURIComponent(id)}`))
      } catch (cause) {
        // The analysis keeps running on the server; trying again must not start a new one.
        throw new AnalysisInterrupted(id, { cause })
      }
      if (state.status === 'done' && state.analysis) return state.analysis
      if (state.status === 'failed') {
        throw new AnalysisFailed(state.error?.code ?? 'unknown', state.error?.retryable ?? false)
      }
      if (now() >= deadline) throw new AnalysisInterrupted(id)
      const wait = state.retry_after_ms ?? 1000
      await sleep(Math.min(MAX_WAIT_MS, Math.max(MIN_WAIT_MS, wait)))
    }
  }

  async function start(request: AnalysisRequest): Promise<Analysis> {
    const started = await json<AnalysisStarted>(await postJson(`${base}/analysis`, request))
    return resume(started.id)
  }

  return {
    analyze: async (photo) => start({ upload_id: await upload(photo) }),
    describe: (description) => start({ description }),
    resume,
    async decide(decision) {
      const response = await postJson(`${base}/decision`, decision)
      if (!response.ok) {
        throw new BackendError(response.status, `Backend antwortet mit ${response.status}`)
      }
    },
  }
}
