import { rm } from 'node:fs/promises'
import { join } from 'node:path'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vitest/config'

// Only what the app needs. connect-src gets the S3 upload host once the backend exists.
// frame-ancestors only works as a header: CloudFront sets it later (stage 4).
const CSP = [
  "default-src 'self'",
  "img-src 'self' blob:", // blob: for the photo preview; data: would allow injected images
  "connect-src 'self'", // stage 4 adds the S3 upload origin here
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'none'",
].join('; ')

// Production build only: the dev server needs inline scripts for hot reload, and the mock.
function hardenBuild(): Plugin {
  let outDir = 'dist'
  return {
    name: 'harden-build',
    apply: 'build',
    configResolved(config) {
      outDir = config.build.outDir
    },
    transformIndexHtml: () => [
      { tag: 'meta', attrs: { 'http-equiv': 'Content-Security-Policy', content: CSP }, injectTo: 'head-prepend' },
    ],
    // public/ is copied as it is; the MSW worker has no business in production.
    async closeBundle() {
      await rm(join(outDir, 'mockServiceWorker.js'), { force: true })
    },
  }
}

export default defineConfig({
  plugins: [react(), hardenBuild()],
  test: {
    environment: 'jsdom',
    globals: true,
    restoreMocks: true, // a spy never outlives its test, even when the test fails
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'], // e2e/ belongs to Playwright
  },
})
