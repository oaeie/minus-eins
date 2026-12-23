import { http, HttpResponse } from 'msw'
import examples from './examples.json' with { type: 'json' }
import type { Analysis, UploadTarget } from './types'

// Mock backend for development and tests. Made-up examples, no call to AWS.
// The three answers come in turn, so every check status can be seen.
// Texts shown to the user stay German.

// The examples live in JSON so the Python tests can check them against `check()`: if a rule or a
// reason changes there, the app's tests fail instead of testing against stale answers.
export const EXAMPLES = examples as Analysis[]

export function handlers(examples: Analysis[] = EXAMPLES) {
  let next = 0
  return [
    http.post('/api/upload-target', () =>
      HttpResponse.json<UploadTarget>({ url: '/mock/upload', key: 'photo-1' }),
    ),
    http.put('/mock/upload', () => new HttpResponse(null, { status: 200 })),
    http.post('/api/analysis', () => {
      const analysis = examples[next % examples.length]
      next += 1
      return HttpResponse.json(analysis)
    }),
    http.post('/api/decision', () => new HttpResponse(null, { status: 204 })),
  ]
}
