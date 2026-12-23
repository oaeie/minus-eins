import { useEffect, useRef, useState } from 'react'
import { backend as realBackend, type Backend } from './api/client'
import type { Analysis } from './api/types'
import { userMessage } from './errors'
import { preparePhoto } from './image'
import { Result } from './Result'

const COUNTER_KEY = 'minus-eins.gone'

type State =
  | { kind: 'start' }
  | { kind: 'loading' }
  | { kind: 'result'; analysis: Analysis; notice?: string }
  | { kind: 'deciding'; analysis: Analysis } // buttons locked until the backend answered
  | { kind: 'error'; message: string; retry?: () => void }

interface Props {
  backend?: Backend
  prepare?: (photo: Blob) => Promise<Blob>
}

function readCounter(): number {
  const count = Number(localStorage.getItem(COUNTER_KEY) ?? '0')
  return Number.isFinite(count) && count >= 0 ? count : 0
}

// Backend and photo preparation are passed in, so tests can replace them.
export default function App({ backend = realBackend(), prepare = preparePhoto }: Props) {
  const [state, setState] = useState<State>({ kind: 'start' })
  const [gone, setGone] = useState(readCounter)
  const [status, setStatus] = useState('') // read out by screen readers, not shown
  const input = useRef<HTMLInputElement>(null)
  const photoButton = useRef<HTMLButtonElement>(null)
  const errorButton = useRef<HTMLButtonElement>(null)
  const returnedToStart = useRef(false)

  useEffect(() => {
    if (state.kind === 'error') errorButton.current?.focus()
    if (state.kind === 'start' && returnedToStart.current) photoButton.current?.focus()
  }, [state])

  function fail(error: unknown, retry?: () => void) {
    console.error(error)
    setStatus('')
    setState({ kind: 'error', message: userMessage(error), retry })
  }

  async function analyze(photo: Blob) {
    setState({ kind: 'loading' })
    setStatus('Wird erkannt …')
    try {
      const analysis = await backend.analyze(photo)
      setStatus('')
      setState({ kind: 'result', analysis })
    } catch (error) {
      // The prepared photo is kept, so trying again does not need a new photo.
      fail(error, () => void analyze(photo))
    }
  }

  async function photoSelected(file: File | undefined) {
    if (!file) return
    setState({ kind: 'loading' })
    let photo: Blob
    try {
      photo = await prepare(file)
    } catch (error) {
      fail(error)
      return
    }
    await analyze(photo)
  }

  async function decide(analysis: Analysis, approved: boolean) {
    setState({ kind: 'deciding', analysis })
    try {
      await backend.decide({ id: analysis.id, approved })
    } catch (error) {
      console.error(error)
      setState({
        kind: 'result',
        analysis,
        notice: 'Nicht gespeichert. Bitte nochmal tippen.',
      })
      return
    }
    if (approved) {
      // Safe without an updater function: the buttons stay locked until this point.
      const count = gone + 1
      localStorage.setItem(COUNTER_KEY, String(count))
      setGone(count)
      setStatus(`Freigegeben. ${count} Gegenstände weg.`)
    } else {
      setStatus('Verworfen.')
    }
    toStart()
  }

  function toStart() {
    returnedToStart.current = true
    setState({ kind: 'start' })
  }

  function takePhoto() {
    toStart()
    input.current?.click()
  }

  return (
    <main>
      <header>
        <h1>Minus Eins</h1>
        <p className="counter">
          <span aria-hidden="true">{gone} weg</span>
          <span className="visually-hidden">{gone} Gegenstände weg</span>
        </p>
      </header>

      <p role="status" className="visually-hidden">
        {status}
      </p>

      {/* Opened by the button; capture opens the rear camera directly on a phone. */}
      <input
        ref={input}
        aria-label="Foto machen"
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        tabIndex={-1}
        onChange={(e) => {
          void photoSelected(e.target.files?.[0])
          e.target.value = ''
        }}
      />

      {state.kind === 'start' && (
        <button
          ref={photoButton}
          type="button"
          className="primary large"
          onClick={() => input.current?.click()}
        >
          Foto machen
        </button>
      )}

      {state.kind === 'loading' && (
        <p className="card" aria-hidden="true">
          Wird erkannt …
        </p>
      )}

      {(state.kind === 'result' || state.kind === 'deciding') && (
        <Result
          analysis={state.analysis}
          busy={state.kind === 'deciding'}
          notice={state.kind === 'result' ? state.notice : undefined}
          onApprove={() => void decide(state.analysis, true)}
          onDiscard={() => void decide(state.analysis, false)}
          onNewPhoto={takePhoto}
        />
      )}

      {state.kind === 'error' && (
        <section className="card" role="alert">
          <h2>Das hat nicht geklappt</h2>
          <p>{state.message}</p>
          <div className="buttons">
            {state.retry && (
              <button ref={errorButton} type="button" className="primary" onClick={state.retry}>
                Nochmal versuchen
              </button>
            )}
            <button
              ref={state.retry ? undefined : errorButton}
              type="button"
              onClick={takePhoto}
            >
              Neues Foto
            </button>
          </div>
        </section>
      )}
    </main>
  )
}
