import { http, HttpResponse } from 'msw'
import { server } from '../test/setup'
import { backend } from './client'
import { EXAMPLES } from './mock'

const photo = new Blob([new Uint8Array([0xff, 0xd8, 0xff, 0xd9])], { type: 'image/jpeg' })

describe('analyze', () => {
  it('uploads the photo to the presigned URL, then asks for the analysis by key', async () => {
    const calls: string[] = []
    let uploaded: { type: string | null; bytes: number[] } | undefined
    let analysisBody: unknown
    server.use(
      http.post('/api/upload-target', () => {
        calls.push('upload-target')
        return HttpResponse.json({ url: '/mock/upload', key: 'photo-42' })
      }),
      http.put('/mock/upload', async ({ request }) => {
        calls.push('upload')
        uploaded = {
          type: request.headers.get('Content-Type'),
          bytes: [...new Uint8Array(await request.arrayBuffer())],
        }
        return new HttpResponse(null, { status: 200 })
      }),
      http.post('/api/analysis', async ({ request }) => {
        calls.push('analysis')
        analysisBody = await request.json()
        return HttpResponse.json(EXAMPLES[0])
      }),
    )

    const analysis = await backend().analyze(photo)

    expect(calls).toEqual(['upload-target', 'upload', 'analysis'])
    expect(uploaded).toEqual({ type: 'image/jpeg', bytes: [0xff, 0xd8, 0xff, 0xd9] })
    expect(analysisBody).toEqual({ key: 'photo-42' })
    expect(analysis).toEqual(EXAMPLES[0])
  })

  it('uses the given base path', async () => {
    server.use(
      http.post('/other/upload-target', () =>
        HttpResponse.json({ url: '/mock/upload', key: 'k' }),
      ),
      http.post('/other/analysis', () => HttpResponse.json(EXAMPLES[1])),
    )
    await expect(backend('/other').analyze(photo)).resolves.toEqual(EXAMPLES[1])
  })

  it('stops when the upload fails and never asks for an analysis', async () => {
    let analysisCalled = false
    server.use(
      http.put('/mock/upload', () => new HttpResponse(null, { status: 403 })),
      http.post('/api/analysis', () => {
        analysisCalled = true
        return HttpResponse.json(EXAMPLES[0])
      }),
    )
    await expect(backend().analyze(photo)).rejects.toThrow('Upload fehlgeschlagen: 403')
    expect(analysisCalled).toBe(false)
  })

  it('reports a failed analysis with its status', async () => {
    server.use(http.post('/api/analysis', () => new HttpResponse(null, { status: 500 })))
    await expect(backend().analyze(photo)).rejects.toThrow('Backend antwortet mit 500')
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
