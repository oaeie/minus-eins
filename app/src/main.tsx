import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import './index.css'

// In der Entwicklung antwortet die Attrappe statt des Backends. Aus mit VITE_ATTRAPPE=aus.
async function attrappeStarten() {
  if (!import.meta.env.DEV || import.meta.env.VITE_ATTRAPPE === 'aus') return
  const { setupWorker } = await import('msw/browser')
  const { handlers } = await import('./api/attrappe')
  await setupWorker(...handlers()).start({ onUnhandledFrame: 'bypass' })
}

const wurzel = document.getElementById('root')
if (!wurzel) throw new Error('Element #root fehlt in index.html')

void attrappeStarten().then(() =>
  createRoot(wurzel).render(
    <StrictMode>
      <App />
    </StrictMode>,
  ),
)
