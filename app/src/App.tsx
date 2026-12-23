import { useEffect, useId, useRef, useState } from 'react'
import { backend as realBackend, type Backend } from './api/client'
import type { Analysis } from './api/types'
import { AnalysisInterrupted, userMessage } from './errors'
import { preparePhoto } from './image'
import { itemsGone } from './labels'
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
  const loadingCard = useRef<HTMLParagraphElement>(null)
  const errorCard = useRef<HTMLElement>(null)
  const returnedToStart = useRef(false)
  const errorTitle = useId()
  const errorText = useId()

  // Focus follows the content, so screen readers read what just appeared.
  useEffect(() => {
    if (state.kind === 'loading') loadingCard.current?.focus()
    if (state.kind === 'error') errorCard.current?.focus()
    if (state.kind === 'start' && returnedToStart.current) photoButton.current?.focus()
  }, [state.kind])

  function fail(error: unknown, retry?: () => void) {
    console.error(error)
    setStatus('')
    setState({ kind: 'error', message: userMessage(error), retry })
  }

  async function run(work: () => Promise<Analysis>, again: () => void) {
    setState({ kind: 'loading' })
    try {
      const analysis = await work()
      setState({ kind: 'result', analysis })
    } catch (error) {
      // An analysis that was started keeps running on the server: ask for it again instead of
      // uploading anew and paying for a second model call.
      const retry =
        error instanceof AnalysisInterrupted ? () => void resume(error.id) : again
      fail(error, retry)
    }
  }

  function analyze(photo: Blob) {
    // The prepared photo is kept, so trying again does not need a new photo.
    return run(() => backend.analyze(photo), () => void analyze(photo))
  }

  function resume(id: string) {
    return run(() => backend.resume(id), () => void resume(id))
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

  async function decide(analysis: Analysis, approved: boolean, done: string) {
    setState({ kind: 'deciding', analysis })
    setStatus('Speichert …')
    try {
      await backend.decide({ id: analysis.id, approved })
    } catch (error) {
      console.error(error)
      setStatus('')
      setState({ kind: 'result', analysis, notice: 'Nicht gespeichert. Bitte nochmal tippen.' })
      return
    }
    if (approved) {
      // Safe without an updater function: the buttons stay locked until this point.
      const count = gone + 1
      localStorage.setItem(COUNTER_KEY, String(count))
      setGone(count)
      setStatus(`${done} ${itemsGone(count)}.`)
    } else {
      setStatus(done)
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
          <span className="visually-hidden">{itemsGone(gone)}</span>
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
        <>
          <button
            ref={photoButton}
            type="button"
            className="primary large"
            onClick={() => input.current?.click()}
          >
            Foto machen
          </button>
          <p className="hint">
            Foto machen, Vorschlag bekommen: verkaufen, spenden oder richtig entsorgen.
          </p>
        </>
      )}

      {state.kind === 'loading' && (
        <p className="card" ref={loadingCard} tabIndex={-1}>
          Wird erkannt …
        </p>
      )}

      {(state.kind === 'result' || state.kind === 'deciding') && (
        <Result
          analysis={state.analysis}
          busy={state.kind === 'deciding'}
          notice={state.kind === 'result' ? state.notice : undefined}
          onApprove={() => void decide(state.analysis, true, 'Freigegeben.')}
          onDiscard={() => void decide(state.analysis, false, 'Verworfen.')}
          onAcknowledge={() => void decide(state.analysis, false, 'Erledigt.')}
          onNewPhoto={takePhoto}
          onCancel={toStart}
        />
      )}

      {state.kind === 'error' && (
        // Focused as a whole: the screen reader reads title and message together, once.
        <section
          className="card"
          ref={errorCard}
          tabIndex={-1}
          aria-labelledby={errorTitle}
          aria-describedby={errorText}
        >
          <h2 id={errorTitle}>Das hat nicht geklappt</h2>
          <p id={errorText}>{state.message}</p>
          <div className="buttons">
            {state.retry && (
              <button type="button" className="primary" onClick={state.retry}>
                Nochmal versuchen
              </button>
            )}
            <button type="button" onClick={takePhoto}>
              Neues Foto
            </button>
          </div>
        </section>
      )}
    </main>
  )
}
