import { readdirSync, readFileSync } from 'node:fs'
import { expect, test, type Page } from '@playwright/test'
import { EXAMPLES } from '../src/api/mock'
import type { Analysis, Decision } from '../src/api/types'
import { readJpeg } from './jpeg'

// 2000 x 1500 pixels, EXIF orientation 6 (phone held upright) and a made-up GPS position.
const PHOTO = new URL('./fixtures/photo-with-gps.jpg', import.meta.url).pathname
const [approval, referral] = EXAMPLES as [Analysis, Analysis]

interface Backend {
  uploads: Buffer[]
  decisions: Decision[]
}

// Plays the backend in the browser: the production build talks to /api like it will on AWS.
async function fakeBackend(page: Page, analysis: Analysis): Promise<Backend> {
  const backend: Backend = { uploads: [], decisions: [] }
  await page.route('**/api/upload-target', (route) =>
    route.fulfill({ json: { url: '/s3-upload', key: 'photo-1' } }),
  )
  await page.route('**/s3-upload', (route) => {
    backend.uploads.push(route.request().postDataBuffer() ?? Buffer.alloc(0))
    return route.fulfill({ status: 200 })
  })
  await page.route('**/api/analysis', (route) => route.fulfill({ json: analysis }))
  await page.route('**/api/decision', (route) => {
    backend.decisions.push(route.request().postDataJSON() as Decision)
    return route.fulfill({ status: 204 })
  })
  return backend
}

async function takePhoto(page: Page) {
  await page.getByLabel('Foto machen').setInputFiles(PHOTO)
}

const GPS = 0x8825
const ORIENTATION = 0x0112
// The only EXIF tags allowed in the upload. Chromium writes no EXIF at all; WebKit writes a
// fresh block with colour space and pixel size. Anything else (GPS, camera, time) fails.
const HARMLESS_TAGS = new Set([0x8769, 0xa001, 0xa002, 0xa003]) // Exif pointer, sRGB, width, height

test('the uploaded photo is upright, small and carries no GPS or other metadata', async ({
  page,
}) => {
  const original = readJpeg(readFileSync(PHOTO))
  expect(original.exifTags).toEqual(expect.arrayContaining([GPS, ORIENTATION])) // sanity check

  const backend = await fakeBackend(page, approval)
  await page.goto('/')
  await takePhoto(page)
  await expect(page.getByRole('heading', { name: 'Toaster' })).toBeVisible()

  expect(backend.uploads).toHaveLength(1)
  const upload = readJpeg(backend.uploads[0]!)
  expect({ width: upload.width, height: upload.height }).toEqual({ width: 960, height: 1280 })
  expect(upload.exifTags.filter((tag) => !HARMLESS_TAGS.has(tag))).toEqual([])
})

test('approve: proposal with citation, then the counter goes up and stays', async ({ page }) => {
  const backend = await fakeBackend(page, approval)
  await page.goto('/')
  await expect(page.getByLabel('Gegenstände weg')).toHaveText('0 weg')

  await takePhoto(page)
  const result = page.getByRole('region', { name: 'Ergebnis' })
  await expect(result).toContainText('Entsorgen über Wertstoffhof')
  await expect(result).toContainText('Elektrokleingeräte: Wertstoffhof')
  await page.getByRole('button', { name: 'Freigeben' }).click()

  await expect(page.getByLabel('Gegenstände weg')).toHaveText('1 weg')
  expect(backend.decisions).toEqual([{ id: 'example-approval', approved: true }])

  await page.reload()
  await expect(page.getByLabel('Gegenstände weg')).toHaveText('1 weg')
})

test('referral: reason shown, approval impossible', async ({ page }) => {
  const backend = await fakeBackend(page, referral)
  await page.goto('/')
  await takePhoto(page)

  await expect(page.getByRole('alert')).toContainText('Abfallberatung')
  await expect(page.getByRole('button', { name: 'Freigeben' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Verstanden' }).click()

  await expect(page.getByText('Foto machen')).toBeVisible()
  expect(backend.decisions).toEqual([{ id: 'example-referral', approved: false }])
})

test('backend down: a clear error and a way back', async ({ page }) => {
  await page.route('**/api/upload-target', (route) => route.fulfill({ status: 503 }))
  await page.goto('/')
  await takePhoto(page)

  await expect(page.getByRole('alert')).toContainText('503')
  await page.getByRole('button', { name: 'Zurück' }).click()
  await expect(page.getByText('Foto machen')).toBeVisible()
})

test('fits the phone: main button reachable, large enough, no sideways scrolling', async ({
  page,
}) => {
  await page.goto('/')
  const button = page.getByText('Foto machen')
  await expect(button).toBeInViewport()
  const box = await button.boundingBox()
  expect(box?.height).toBeGreaterThanOrEqual(44) // minimum touch target
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBe(0)
})

test('the production build contains no mock', async ({ page }) => {
  // webServer built dist/ before the tests; every chunk counts, also lazily loaded ones.
  const assets = new URL('../dist/assets/', import.meta.url).pathname
  const code = readdirSync(assets)
    .filter((name) => name.endsWith('.js'))
    .map((name) => readFileSync(assets + name, 'utf-8'))
    .join('\n')
  expect(code).toContain('Foto machen') // sanity check: this is the app
  expect(code).not.toContain('example-approval')
  expect(code).not.toContain('setupWorker')

  await page.goto('/')
  await expect(page.getByText('Foto machen')).toBeVisible()
})
