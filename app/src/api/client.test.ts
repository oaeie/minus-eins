import { http, HttpResponse } from 'msw'
import { AnalysisFailed, AnalysisInterrupted } from '../errors'
import { server, TestForm, testBackend as backend } from '../test/setup'
import type { Options } from './client'
import { EXAMPLES } from './mock'
import type { AnalysisState } from './types'

const photo = new Blob([new Uint8Array([0xff, 0xd8, 0xff, 0xd9])], { type: 'image/jpeg' })
const [first, second] = EXAMPLES as [(typeof EXAMPLES)[0], (typeof EXAMPLES)[0]]

// No real waiting in tests: the clock moves by what the client sleeps.
function fastClock(): Required<Pick<Options, 'sleep' | 'now'>> & { slept: number[] } {
  let time = 0
  const slept: number[] = []
  return {
    slept,
    now: () => time,
    sleep: async (ms) => {
      slept.push(ms)
      time += ms
    },
  }
}

function states(...answers: AnalysisState[]) {
  const asked: string[] = []
  server.use(
    http.get('/api/analysis/:id', ({ params }) => {
      asked.push(String(params.id))
      return HttpResponse.json(answers[Math.min(asked.length - 1, answers.length - 1)])
    }),
  )
  return asked
}

describe('analyze', () => {
  it('uploads by presigned POST, starts the analysis by upload id, then polls it', async () => {
    const calls: string[] = []
    let started: unknown
    // Keeps the forms the client builds (see test/setup.ts for why they are not read back).
    const forms: TestForm[] = []
    class RecordingForm extends TestForm {
      constructor() {
        super()
        forms.push(this)
      }
    }
    server.use(
      http.post('/api/upload-target', () => {
        calls.push('upload-target')
        return HttpResponse.json({
          url: '/mock/upload',
          fields: { key: 'uploads/u-1/x.jpg', policy: 'signed' },
          upload_id: 'u-1',
        })
      }),
      http.post('/mock/upload', ({ request }) => {
        calls.push(`upload ${request.headers.get('Content-Type')?.split(';')[0]}`)
        return new HttpResponse(null, { status: 204 })
      }),
      http.post('/api/analysis', async ({ request }) => {
        calls.push('analysis')
        started = await request.json()
        return HttpResponse.json({ id: first.id })
      }),
    )
    const asked = states(
      { id: first.id, status: 'pending', retry_after_ms: 300 },
      { id: first.id, status: 'done', analysis: first },
    )
    const clock = fastClock()

    const analysis = await backend({ ...clock, FormData: RecordingForm }).analyze(photo)

    expect(calls).toEqual(['upload-target', 'upload multipart/form-data', 'analysis'])
    // The signed fields come first and unchanged, the file last: S3 checks both.
    expect(forms).toHaveLength(1)
    const appended = forms[0]!.entries_
    expect(appended.map(([name]) => name)).toEqual(['key', 'policy', 'file'])
    expect(appended[1]![1]).toBe('signed')
    const file = appended[2]![1] as Blob
    expect(file.type).toBe('image/jpeg')
    expect([...new Uint8Array(await file.arrayBuffer())]).toEqual([0xff, 0xd8, 0xff, 0xd9])
    expect(started).toEqual({ upload_id: 'u-1' })
    expect(asked).toEqual([first.id, first.id])
    expect(clock.slept).toEqual([300])
    expect(analysis).toEqual(first)
  })

  it('uses the given base path', async () => {
    server.use(
      http.post('/other/upload-target', () =>
        HttpResponse.json({ url: '/mock/upload', fields: {}, upload_id: 'u' }),
      ),
      http.post('/other/analysis', () => HttpResponse.json({ id: second.id })),
      http.get('/other/analysis/:id', () =>
        HttpResponse.json({ id: second.id, status: 'done', analysis: second }),
      ),
    )
    await expect(backend({ base: '/other' }).analyze(photo)).resolves.toEqual(second)
  })

  it('stops when the upload fails and never starts an analysis', async () => {
    let analysisCalled = false
    server.use(
      http.post('/mock/upload', () => new HttpResponse(null, { status: 403 })),
      http.post('/api/analysis', () => {
        analysisCalled = true
        return HttpResponse.json({ id: 'x' })
      }),
    )
    await expect(backend().analyze(photo)).rejects.toThrow('Upload fehlgeschlagen: 403')
    expect(analysisCalled).toBe(false)
  })

  it('reports a refused start with its status', async () => {
    server.use(http.post('/api/analysis', () => new HttpResponse(null, { status: 500 })))
    await expect(backend().analyze(photo)).rejects.toThrow('Backend antwortet mit 500')
  })

  it('a failed analysis says whether trying again can help', async () => {
    states({ id: first.id, status: 'failed', error: { code: 'Throttling', retryable: true } })
    const error = await backend(fastClock()).analyze(photo).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(AnalysisFailed)
    expect(error).toMatchObject({ code: 'Throttling', retryable: true })
  })

  it('gives up after the time limit, but keeps the id to ask again later', async () => {
    server.use(http.post('/api/analysis', () => HttpResponse.json({ id: first.id })))
    states({ id: first.id, status: 'pending', retry_after_ms: 1000 })
    const clock = fastClock()
    const error = await backend({ ...clock, timeoutMs: 3000 })
      .analyze(photo)
      .catch((e: unknown) => e)
    expect(error).toBeInstanceOf(AnalysisInterrupted)
    expect(error).toMatchObject({ id: first.id })
    expect(clock.slept).toEqual([1000, 1000, 1000])
  })

  it('a lost connection while polling keeps the id as well', async () => {
    server.use(http.get('/api/analysis/:id', () => HttpResponse.error()))
    const error = await backend(fastClock()).analyze(photo).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(AnalysisInterrupted)
  })

  it.each([
    [0, 100],
    [50_000, 5000],
  ])('waits within bounds whatever the server says (%i ms → %i ms)', async (said, waited) => {
    states(
      { id: first.id, status: 'pending', retry_after_ms: said },
      { id: first.id, status: 'done', analysis: first },
    )
    const clock = fastClock()
    await backend(clock).analyze(photo)
    expect(clock.slept).toEqual([waited])
  })
})

describe('resume', () => {
  it('asks for the running analysis without uploading again', async () => {
    let uploads = 0
    server.use(
      http.post('/api/upload-target', () => {
        uploads += 1
        return HttpResponse.json({ url: '/mock/upload', fields: {}, upload_id: 'u' })
      }),
    )
    const asked = states({ id: 'a-7', status: 'done', analysis: first })
    await expect(backend(fastClock()).resume('a-7')).resolves.toEqual(first)
    expect(asked).toEqual(['a-7'])
    expect(uploads).toBe(0)
  })

  it('puts the id safely into the path', async () => {
    const asked = states({ id: 'a/b', status: 'done', analysis: first })
    await backend(fastClock()).resume('a/b')
    expect(asked).toEqual(['a/b'])
  })
})

describe('decide', () => {
  it('sends the decision as JSON', async () => {
    let body: unknown
    server.use(
      http.post('/api/decision', async ({ request }) => {
        body = await request.json()
        return new HttpResponse(null, { status: 204 })
      }),
    )
    await backend().decide({ id: 'a-1', approved: false })
    expect(body).toEqual({ id: 'a-1', approved: false })
  })

  it('reports a failed decision with its status', async () => {
    server.use(http.post('/api/decision', () => new HttpResponse(null, { status: 409 })))
    await expect(backend().decide({ id: 'a-1', approved: true })).rejects.toThrow(
      'Backend antwortet mit 409',
    )
  })
})
