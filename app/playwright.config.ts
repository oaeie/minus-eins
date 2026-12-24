import { defineConfig, devices } from '@playwright/test'

// End-to-end tests against the production build (`vite preview`), on two phones.
// The build contains no mock: each test answers the API itself with page.route.
const PORT = 4173

export default defineConfig({
  testDir: 'e2e',
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  failOnFlakyTests: !!process.env.CI, // a retry may show a flake, never hide it
  reporter: process.env.CI ? [['github'], ['list']] : 'list',
  use: {
    baseURL: `http://localhost:${PORT}`,
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'Android', use: { ...devices['Pixel 7'] } },
    { name: 'iPhone', use: { ...devices['iPhone 15'] } },
  ],
  webServer: {
    command: `npm run build && npx vite preview --port ${PORT} --strictPort`,
    url: `http://localhost:${PORT}`,
    reuseExistingServer: !process.env.CI,
  },
})
