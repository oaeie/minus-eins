// Just enough of a JPEG reader to check what the app uploads: size and EXIF tags.

export interface JpegInfo {
  width: number
  height: number
  exifTags: number[] // tag IDs from IFD0 and the Exif sub-IFD, empty without EXIF
}

// Start-of-frame markers carry the image size. C4, C8 and CC are other segments.
const SOF = new Set([0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf])
const EXIF_IFD_POINTER = 0x8769

export function readJpeg(bytes: Buffer): JpegInfo {
  if (bytes[0] !== 0xff || bytes[1] !== 0xd8) throw new Error('not a JPEG')
  let exifTags: number[] = []
  let offset = 2
  while (offset + 4 <= bytes.length) {
    if (bytes[offset] !== 0xff) throw new Error(`broken segment at ${offset}`)
    const marker = bytes[offset + 1] ?? 0
    const length = bytes.readUInt16BE(offset + 2)
    if (marker === 0xe1 && bytes.toString('latin1', offset + 4, offset + 8) === 'Exif') {
      exifTags = readExifTags(bytes.subarray(offset + 10, offset + 2 + length))
    }
    if (SOF.has(marker)) {
      return {
        height: bytes.readUInt16BE(offset + 5),
        width: bytes.readUInt16BE(offset + 7),
        exifTags,
      }
    }
    offset += 2 + length
  }
  throw new Error('no frame header found')
}

// EXIF is a small TIFF file: byte order, then directories of 12-byte entries.
function readExifTags(tiff: Buffer): number[] {
  const little = tiff.toString('latin1', 0, 2) === 'II'
  const u16 = (at: number) => (little ? tiff.readUInt16LE(at) : tiff.readUInt16BE(at))
  const u32 = (at: number) => (little ? tiff.readUInt32LE(at) : tiff.readUInt32BE(at))

  const tags: number[] = []
  const readDirectory = (start: number) => {
    const count = u16(start)
    for (let i = 0; i < count; i++) {
      const entry = start + 2 + i * 12
      const tag = u16(entry)
      tags.push(tag)
      if (tag === EXIF_IFD_POINTER) readDirectory(u32(entry + 8))
    }
  }
  readDirectory(u32(4))
  return tags
}
