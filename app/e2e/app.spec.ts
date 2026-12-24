import { readdirSync, readFileSync } from 'node:fs'
import { expect, test, type Page } from '@playwright/test'
import { EXAMPLES } from '../src/api/mock'
import type { Analysis, Decision } from '../src/api/types'
import { readJpeg } from './jpeg'

// 2000 x 1500 pixels, EXIF orientation 6 (phone held upright) and a made-up GPS position.
const PHOTO = new URL('./fixtures/photo-with-gps.jpg', import.meta.url).pathname
const [approval, referral, , confirmation] = EXAMPLES as [Analysis, Analysis, Analysis, Analysis]

interface Backend {
  fields: string[][] // the form field names of each upload, in order
  started: unknown[] // bodies of POST /api/analysis
  polls: number
  decisions: Decision[]
}

// WebKit hands Playwright a multipart body without its file part, so the files are recorded in
// the page, at the moment the app puts them into the form.
async function recordFiles(page: Page) {
  await page.addInitScript(() => {
    const files: Blob[] = []
    Object.assign(window, { recordedFiles: files })
    const append = FormData.prototype.append
    FormData.prototype.append = function (this: FormData, ...args: [string, string | Blob]) {
      if (args[1] instanceof Blob) files.push(args[1])
      return append.apply(this, args as Parameters<FormData['append']>)
    }
  })
}

async function uploadedPhotos(page: Page): Promise<Buffer[]> {
  const files = await page.evaluate(() =>
    Promise.all(
      (window as unknown as { recordedFiles: Blob[] }).recordedFiles.map(async (file) => [
        ...new Uint8Array(await file.arrayBuffer()),
      ]),
    ),
  )
  return files.map((bytes) => Buffer.from(bytes))
}

function fieldNames(body: Buffer): string[] {
  return [...body.toString('latin1').matchAll(/\bname="([^"]+)"/g)].map((match) => match[1]!)
}

// Plays the backend in the browser: the production build talks to /api like it will on AWS.
// The analysis answers "pending" once, so every test also goes through the polling.
async function fakeBackend(page: Page, analysis: Analysis): Promise<Backend> {
  const backend: Backend = { fields: [], started: [], polls: 0, decisions: [] }
  await recordFiles(page)
  await page.route('**/api/upload-target', (route) =>
    route.fulfill({
      json: { url: '/s3-upload', fields: { key: 'uploads/u-1/photo.jpg' }, upload_id: 'u-1' },
    }),
  )
  await page.route('**/s3-upload', (route) => {
    backend.fields.push(fieldNames(route.request().postDataBuffer() ?? Buffer.alloc(0)))
    return route.fulfill({ status: 204 })
  })
  await page.route('**/api/analysis', (route) => {
    backend.started.push(route.request().postDataJSON())
    return route.fulfill({ json: { id: analysis.id } })
  })
  await page.route(`**/api/analysis/${analysis.id}`, (route) => {
    backend.polls += 1
    return route.fulfill({
      json:
        backend.polls === 1
          ? { id: analysis.id, status: 'pending', retry_after_ms: 100 }
          : { id: analysis.id, status: 'done', analysis },
    })
  })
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

  const uploads = await uploadedPhotos(page)
  expect(uploads).toHaveLength(1)
  expect(backend.fields).toHaveLength(1)
  // Presigned POST: the signed fields first, the file last, or S3 rejects the upload.
  expect(backend.fields[0]!.slice(0, 1)).toEqual(['key'])
  expect(backend.started).toEqual([{ upload_id: 'u-1' }])
  expect(backend.polls).toBe(2)
  const upload = readJpeg(uploads[0]!)
  expect({ width: upload.width, height: upload.height }).toEqual({ width: 960, height: 1280 })
  expect(upload.exifTags.filter((tag) => !HARMLESS_TAGS.has(tag))).toEqual([])
})

test('approve: proposal with citation, then the counter goes up and stays', async ({ page }) => {
  const backend = await fakeBackend(page, approval)
  await page.goto('/')
  await expect(page.getByText('0 Gegenstände weg', { exact: true })).toBeAttached()

  await takePhoto(page)
  const result = page.getByRole('region', { name: 'Toaster' })
  await expect(result).toContainText('Entsorgen über Wertstoffhof')
  await expect(result).toContainText('Elektrokleingeräte: Wertstoffhof')
  await page.getByRole('button', { name: 'Freigeben' }).click()

  await expect(page.getByText('1 Gegenstand weg', { exact: true })).toBeAttached()
  await expect(page.getByText('Weg damit!')).toBeVisible()
  expect(backend.decisions).toEqual([{ id: 'example-approval', approved: true }])

  await page.reload()
  await expect(page.getByText('1 Gegenstand weg', { exact: true })).toBeAttached()
})

test('referral: reason shown, approval impossible', async ({ page }) => {
  const backend = await fakeBackend(page, referral)
  await page.goto('/')
  await takePhoto(page)

  await expect(page.getByRole('region', { name: 'Akku' })).toContainText('Abfallberatung')
  await expect(page.getByRole('button', { name: 'Freigeben' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Verstanden' }).click()

  await expect(page.getByRole('button', { name: 'Foto machen' })).toBeVisible()
  expect(backend.decisions).toEqual([{ id: 'example-referral', approved: false }])
})

test('confirmation: the city allows the bin only after a yes', async ({ page }) => {
  const backend = await fakeBackend(page, confirmation)
  await page.goto('/')
  await takePhoto(page)
  await expect(page.getByText('Ist es eine Glühbirne, keine LED- oder Energiesparlampe?')).toBeVisible()
  await page.getByRole('button', { name: 'Ja, freigeben' }).click()
  await expect(page.getByText('1 Gegenstand weg', { exact: true })).toBeAttached()
  expect(backend.decisions).toEqual([{ id: 'example-confirmation', approved: true }])
})

test('description instead of a photo: no upload, the text goes to the analysis', async ({
  page,
}) => {
  const backend = await fakeBackend(page, approval)
  await page.goto('/')
  await page.getByRole('button', { name: 'Beschreiben' }).click()
  await page.getByRole('textbox', { name: 'Was willst du loswerden?' }).fill('alter Toaster')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Toaster' })).toBeVisible()
  expect(backend.started).toEqual([{ description: 'alter Toaster' }])
  expect(backend.fields).toEqual([])
})

test("the phone's back button goes to the start and stays in the app", async ({ page }) => {
  await fakeBackend(page, approval)
  await page.goto('/')
  await takePhoto(page)
  await expect(page.getByRole('heading', { name: 'Toaster' })).toBeVisible()
  await page.goBack()
  await expect(page.getByRole('button', { name: 'Foto machen' })).toBeVisible()
  expect(new URL(page.url()).pathname).toBe('/')
})

test('the gallery picker does not force the camera', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByLabel('Foto aus der Galerie')).not.toHaveAttribute('capture')
  await expect(page.getByLabel('Foto machen')).toHaveAttribute('capture', 'environment')
})

function errorCard(page: Page) {
  return page.getByRole('region', { name: 'Das hat nicht geklappt' })
}

test('backend busy: a plain message, then a retry with the same photo', async ({ page }) => {
  const backend = await fakeBackend(page, approval)
  let attempts = 0
  await page.route('**/api/analysis', (route) => {
    attempts += 1
    return attempts === 1
      ? route.fulfill({ status: 503 })
      : route.fulfill({ json: { id: approval.id } })
  })
  await page.goto('/')
  await takePhoto(page)

  const card = errorCard(page)
  await expect(card).toContainText('Gerade ist viel los')
  await expect(card).not.toContainText('503')
  await expect(card).toBeFocused()
  await page.getByRole('button', { name: 'Nochmal versuchen' }).click()

  await expect(page.getByRole('heading', { name: 'Toaster' })).toBeVisible()
  // The analysis never started, so the retry uploads the same prepared photo again.
  const uploads = await uploadedPhotos(page)
  expect(backend.fields).toHaveLength(2)
  expect(uploads).toHaveLength(2)
  expect(uploads[1]!.equals(uploads[0]!)).toBe(true)
})

test('connection lost while waiting: the retry asks again and uploads nothing', async ({
  page,
}) => {
  const backend = await fakeBackend(page, approval)
  let polls = 0
  await page.route(`**/api/analysis/${approval.id}`, (route) => {
    polls += 1
    return polls === 1
      ? route.abort('internetdisconnected')
      : route.fulfill({ json: { id: approval.id, status: 'done', analysis: approval } })
  })
  await page.goto('/')
  await takePhoto(page)

  await expect(errorCard(page)).toContainText('nicht angekommen')
  await page.getByRole('button', { name: 'Nochmal versuchen' }).click()

  await expect(page.getByRole('heading', { name: 'Toaster' })).toBeVisible()
  expect(backend.fields).toHaveLength(1) // no second upload, no second model call
  expect(backend.started).toHaveLength(1)
})

test('fits the phone: buttons reachable, large enough, no sideways scrolling', async ({
  page,
}) => {
  await fakeBackend(page, approval)
  await page.goto('/')
  const noSidewaysScrolling = () =>
    page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)

  const photoButton = page.getByRole('button', { name: 'Foto machen' })
  await expect(photoButton).toBeInViewport()
  expect((await photoButton.boundingBox())?.height).toBeGreaterThanOrEqual(44) // touch target
  expect(await noSidewaysScrolling()).toBe(0)

  await takePhoto(page) // the result card with citation is the widest screen
  for (const name of ['Freigeben', 'Verwerfen']) {
    const button = page.getByRole('button', { name })
    await button.scrollIntoViewIfNeeded()
    expect((await button.boundingBox())?.height).toBeGreaterThanOrEqual(44)
  }
  expect(await noSidewaysScrolling()).toBe(0)
})

test('text at 200 % still fits: buttons wrap instead of scrolling sideways', async ({ page }) => {
  await fakeBackend(page, approval)
  await page.goto('/')
  // Like the phone's text size setting. Through the CSSOM: the CSP rightly blocks a <style> tag.
  await page.evaluate(() => document.documentElement.style.setProperty('font-size', '200%'))
  await takePhoto(page)
  await expect(page.getByRole('button', { name: 'Freigeben' })).toBeVisible()
  // Names what sticks out, so a failure on another system's fonts says where to look.
  const tooWide = await page.evaluate(() => {
    const width = document.documentElement.clientWidth
    return [...document.querySelectorAll('main *:not(.visually-hidden)')]
      .filter((element) => element.getBoundingClientRect().right > width + 0.5)
      .map((element) => `${element.tagName}: ${element.textContent?.slice(0, 30)}`)
  })
  expect(tooWide).toEqual([])
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    ),
  ).toBe(0)
})

test('the content security policy blocks nothing the app needs', async ({ page }) => {
  const violations: string[] = []
  page.on('console', (message) => {
    if (/content security policy/i.test(message.text())) violations.push(message.text())
  })
  page.on('pageerror', (error) => violations.push(error.message))
  await fakeBackend(page, approval)
  await page.goto('/')

  const csp = await page
    .locator('meta[http-equiv="Content-Security-Policy"]')
    .getAttribute('content')
  expect(csp).toContain("default-src 'self'")

  await takePhoto(page)
  await page.getByRole('button', { name: 'Freigeben' }).click()
  await expect(page.getByText('1 Gegenstand weg', { exact: true })).toBeAttached()
  expect(violations).toEqual([])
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
  const dist = new URL('../dist/', import.meta.url).pathname
  expect(readdirSync(dist)).not.toContain('mockServiceWorker.js')

  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Foto machen' })).toBeVisible()
})
