import { useRef, useState } from 'react'
import { backend as realBackend, type Backend } from './api/client'
import type { Analysis } from './api/types'
import { preparePhoto } from './image'
import { Result } from './Result'

const COUNTER_KEY = 'minus-eins.gone'

type State =
  | { kind: 'start' }
  | { kind: 'loading' }
  | { kind: 'result'; analysis: Analysis }
  | { kind: 'error'; message: string }

interface Props {
  backend?: Backend
  prepare?: (photo: Blob) => Promise<Blob>
}

function readCounter(): number {
  return Number(localStorage.getItem(COUNTER_KEY) ?? '0')
}

// Backend and photo preparation are passed in, so tests can replace them.
export default function App({ backend = realBackend(), prepare = preparePhoto }: Props) {
  const [state, setState] = useState<State>({ kind: 'start' })
  const [gone, setGone] = useState(readCounter)
  const input = useRef<HTMLInputElement>(null)

  async function photoSelected(file: File | undefined) {
    if (!file) return
    setState({ kind: 'loading' })
    try {
      const analysis = await backend.analyze(await prepare(file))
      setState({ kind: 'result', analysis })
    } catch (error) {
      setState({ kind: 'error', message: String(error) })
    }
  }

  async function decide(analysis: Analysis, approved: boolean) {
    try {
      await backend.decide({ id: analysis.id, approved })
      if (approved) {
        const count = gone + 1
        localStorage.setItem(COUNTER_KEY, String(count))
        setGone(count)
      }
      setState({ kind: 'start' })
    } catch (error) {
      setState({ kind: 'error', message: String(error) })
    }
  }

  function newPhoto() {
    setState({ kind: 'start' })
    input.current?.click()
  }

  return (
    <main>
      <header>
        <h1>Minus Eins</h1>
        <p className="counter" aria-label="Gegenstände weg">
          {gone} weg
        </p>
      </header>

      {/* capture opens the rear camera directly on a phone */}
      <input
        ref={input}
        id="photo"
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        onChange={(e) => {
          void photoSelected(e.target.files?.[0])
          e.target.value = ''
        }}
      />

      {state.kind === 'start' && (
        <label htmlFor="photo" className="button primary large">
          Foto machen
        </label>
      )}

      {state.kind === 'loading' && <p aria-live="polite">Wird erkannt …</p>}

      {state.kind === 'result' && (
        <Result
          analysis={state.analysis}
          onApprove={() => void decide(state.analysis, true)}
          onDiscard={() => void decide(state.analysis, false)}
          onNewPhoto={newPhoto}
        />
      )}

      {state.kind === 'error' && (
        <section className="card" role="alert">
          <p>Das hat nicht geklappt: {state.message}</p>
          <button type="button" onClick={() => setState({ kind: 'start' })}>
            Zurück
          </button>
        </section>
      )}
    </main>
  )
}
