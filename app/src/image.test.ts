import { PhotoError } from './errors'
import { MAX_EDGE, preparePhoto, targetSize } from './image'

describe('targetSize', () => {
  it('shrinks landscape to the longest edge', () => {
    expect(targetSize(4032, 3024)).toEqual({ width: MAX_EDGE, height: 960 })
  })

  it('shrinks portrait to the longest edge', () => {
    expect(targetSize(3024, 4032)).toEqual({ width: 960, height: MAX_EDGE })
  })

  it('does not enlarge small images', () => {
    expect(targetSize(640, 480)).toEqual({ width: 640, height: 480 })
  })

  it('keeps a square square', () => {
    expect(targetSize(3000, 3000)).toEqual({ width: MAX_EDGE, height: MAX_EDGE })
  })
})

// jsdom has neither createImageBitmap nor a real canvas. The fakes below record the calls;
// the real browser behaviour (EXIF gone, rotation) is covered by the e2e test.
describe('preparePhoto', () => {
  const drawImage = vi.fn()
  const close = vi.fn()
  let createImageBitmap: ReturnType<typeof vi.fn>

  beforeEach(() => {
    drawImage.mockClear()
    close.mockClear()
    createImageBitmap = vi.fn(async () => ({ width: 4032, height: 3024, close }))
    vi.stubGlobal('createImageBitmap', createImageBitmap)
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(
      () => ({ drawImage }) as unknown as CanvasRenderingContext2D,
    )
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(function (
      this: HTMLCanvasElement,
      callback: BlobCallback,
      type?: string,
      quality?: unknown,
    ) {
      callback(new Blob([`${type} ${quality} ${this.width}x${this.height}`], { type }))
    })
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('applies the EXIF orientation, shrinks and re-encodes as JPEG', async () => {
    const original = new Blob(['raw'], { type: 'image/heic' })

    const result = await preparePhoto(original)

    expect(createImageBitmap).toHaveBeenCalledWith(original, { imageOrientation: 'from-image' })
    expect(drawImage).toHaveBeenCalledWith(expect.anything(), 0, 0, MAX_EDGE, 960)
    expect(result.type).toBe('image/jpeg')
    expect(await result.text()).toBe(`image/jpeg 0.85 ${MAX_EDGE}x960`)
  })

  it('releases the bitmap', async () => {
    await preparePhoto(new Blob(['raw']))
    expect(close).toHaveBeenCalledOnce()
  })

  it('a format the browser cannot decode becomes a PhotoError', async () => {
    createImageBitmap.mockRejectedValueOnce(new DOMException('decode failed', 'InvalidStateError'))
    await expect(preparePhoto(new Blob(['heic']))).rejects.toBeInstanceOf(PhotoError)
  })

  it('fails clearly without a 2D context', async () => {
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
    await expect(preparePhoto(new Blob(['raw']))).rejects.toThrow('Canvas wird nicht unterstützt')
  })

  it('fails clearly when the browser cannot encode', async () => {
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((callback) =>
      callback(null),
    )
    await expect(preparePhoto(new Blob(['raw']))).rejects.toThrow(
      'Foto konnte nicht kodiert werden',
    )
  })
})
