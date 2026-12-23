// Foto im Browser verkleinern und neu als JPEG kodieren, bevor es hochgeladen wird.
// Das Neukodieren über ein Canvas verwirft alle Metadaten, auch GPS. Das muss hier passieren,
// weil das Foto später per signierter URL direkt nach S3 geht und nie durch das Backend läuft.

export const MAX_KANTE = 1280 // wie MAX_KANTE in src/minus_eins/bild.py
const QUALITAET = 0.85

export function zielgroesse(
  breite: number,
  hoehe: number,
  max: number = MAX_KANTE,
): { breite: number; hoehe: number } {
  const faktor = Math.min(1, max / Math.max(breite, hoehe))
  return { breite: Math.round(breite * faktor), hoehe: Math.round(hoehe * faktor) }
}

export async function fotoVorbereiten(datei: Blob): Promise<Blob> {
  // "from-image" dreht das Bild nach der EXIF-Ausrichtung, bevor die Metadaten wegfallen.
  const bitmap = await createImageBitmap(datei, { imageOrientation: 'from-image' })
  const groesse = zielgroesse(bitmap.width, bitmap.height)
  const canvas = document.createElement('canvas')
  canvas.width = groesse.breite
  canvas.height = groesse.hoehe
  const kontext = canvas.getContext('2d')
  if (!kontext) throw new Error('Canvas wird nicht unterstützt')
  kontext.drawImage(bitmap, 0, 0, groesse.breite, groesse.hoehe)
  bitmap.close()
  return new Promise((erfolg, fehler) =>
    canvas.toBlob(
      (blob) => (blob ? erfolg(blob) : fehler(new Error('Foto konnte nicht kodiert werden'))),
      'image/jpeg',
      QUALITAET,
    ),
  )
}
