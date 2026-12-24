// Shrink the photo in the browser and re-encode it as JPEG before it is uploaded.
// Re-encoding through a canvas drops all metadata, GPS included. This has to happen here,
// because the photo later goes straight to S3 via a presigned URL and never passes the backend.

import { PhotoError } from './errors'

export const MAX_EDGE = 1280 // same as MAX_EDGE in src/minus_eins/image.py
const QUALITY = 0.85

export function targetSize(
  width: number,
  height: number,
  max: number = MAX_EDGE,
): { width: number; height: number } {
  const factor = Math.min(1, max / Math.max(width, height))
  return { width: Math.round(width * factor), height: Math.round(height * factor) }
}

export async function preparePhoto(file: Blob): Promise<Blob> {
  // "from-image" rotates the image by its EXIF orientation before the metadata is dropped.
  // Fails for formats the browser cannot decode, e.g. HEIC on a desktop.
  const bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' }).catch(
    (cause: unknown) => {
      throw new PhotoError('Foto konnte nicht gelesen werden', { cause })
    },
  )
  const size = targetSize(bitmap.width, bitmap.height)
  const canvas = document.createElement('canvas')
  canvas.width = size.width
  canvas.height = size.height
  const context = canvas.getContext('2d')
  if (!context) throw new PhotoError('Canvas wird nicht unterstützt')
  context.drawImage(bitmap, 0, 0, size.width, size.height)
  bitmap.close()
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new PhotoError('Foto konnte nicht kodiert werden'))),
      'image/jpeg',
      QUALITY,
    ),
  )
}
