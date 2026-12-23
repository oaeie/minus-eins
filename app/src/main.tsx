import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import './index.css'

// During development the mock answers instead of the backend. Turn off with VITE_MOCK=off.
async function startMock() {
  if (!import.meta.env.DEV || import.meta.env.VITE_MOCK === 'off') return
  const { setupWorker } = await import('msw/browser')
  const { handlers } = await import('./api/mock')
  await setupWorker(...handlers()).start({ onUnhandledFrame: 'bypass' })
}

const root = document.getElementById('root')
if (!root) throw new Error('Element #root fehlt in index.html')

void startMock().then(() =>
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  ),
)
