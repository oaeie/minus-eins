import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll } from 'vitest'
import { backend, type Options } from '../api/client'
import { handlers } from '../api/mock'

// fetch in tests is Node's, and it cannot send a jsdom file inside a FormData (a Vitest and
// jsdom mismatch; the browser has no such problem). Unit tests never read the upload body, so
// this form keeps the file aside and sends only its name. The e2e test checks the real upload.
const probe = () => new Request('http://local/', { method: 'POST', body: new URLSearchParams() })
const NodeFormData = (await probe().formData()).constructor as typeof FormData

export class TestForm extends NodeFormData {
  readonly entries_: Array<[string, string | Blob]> = []

  override append(name: string, value: string | Blob, fileName?: string) {
    this.entries_.push([name, value])
    super.append(name, typeof value === 'string' ? value : String(fileName))
  }
}

export function testBackend(options: Options = {}) {
  return backend({ FormData: TestForm, sleep: async () => {}, ...options })
}

// In tests the mock answers every fetch call. Unknown calls are an error.
export const server = setupServer(...handlers())

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterEach(() => {
  // Fresh handlers: the mock counts analyses, and no test may depend on the one before.
  server.resetHandlers(...handlers())
  cleanup()
  localStorage.clear()
  history.replaceState(null, '') // jsdom keeps history for the whole file
})
afterAll(() => server.close())
