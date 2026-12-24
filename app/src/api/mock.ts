import { http, HttpResponse } from 'msw'
import examples from './examples.json' with { type: 'json' }
import type { Analysis, AnalysisStarted, AnalysisState, UploadTarget } from './types'

// Mock backend for development and tests. Made-up examples, no call to AWS.
// The answers come in turn, for a photo as for a description, so every check status can be seen.
// Texts shown to the user stay German.

// The examples live in JSON so the Python tests can check them against `check()`: if a rule or a
// reason changes there, the app's tests fail instead of testing against stale answers.
export const EXAMPLES = examples as Analysis[]

// Each analysis answers "pending" once, then its result: so the polling runs in tests and dev too.
export function handlers(examples: Analysis[] = EXAMPLES) {
  let next = 0
  const polled = new Set<string>()
  return [
    http.post('/api/upload-target', () =>
      HttpResponse.json<UploadTarget>({
        url: '/mock/upload',
        fields: { key: 'uploads/mock/photo.jpg', policy: 'mock' },
        upload_id: 'upload-1',
      }),
    ),
    http.post('/mock/upload', () => new HttpResponse(null, { status: 204 })),
    http.post('/api/analysis', () => {
      const analysis = examples[next % examples.length]!
      next += 1
      return HttpResponse.json<AnalysisStarted>({ id: analysis.id })
    }),
    http.get('/api/analysis/:id', ({ params }) => {
      const id = String(params.id)
      const analysis = examples.find((example) => example.id === id)
      if (!analysis) return new HttpResponse(null, { status: 404 })
      if (!polled.has(id)) {
        polled.add(id)
        return HttpResponse.json<AnalysisState>({ id, status: 'pending', retry_after_ms: 100 })
      }
      polled.delete(id)
      return HttpResponse.json<AnalysisState>({ id, status: 'done', analysis })
    }),
    http.post('/api/decision', () => new HttpResponse(null, { status: 204 })),
  ]
}
