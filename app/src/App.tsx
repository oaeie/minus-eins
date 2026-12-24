import { useEffect, useId, useRef, useState } from 'react'
import { backend as realBackend, type Backend } from './api/client'
import type { Analysis } from './api/types'
import { AnalysisInterrupted, userMessage } from './errors'
import { preparePhoto } from './image'
import { DESCRIPTION_MAX, itemsGone } from './labels'
import { Result } from './Result'

const COUNTER_KEY = 'minus-eins.gone'

type State =
  | { kind: 'start'; done?: string } // done: shown once after an approval
  | { kind: 'describe' }
  | { kind: 'loading' }
  | { kind: 'result'; analysis: Analysis; notice?: string }
  | { kind: 'deciding'; analysis: Analysis } // buttons locked until the backend answered
  | { kind: 'error'; message: string; retry?: () => void }

interface Props {
  backend?: Backend
  prepare?: (photo: Blob) => Promise<Blob>
}

// Marks the one history entry the app adds, so the phone's back button returns to the start
// instead of leaving the app. The entry stays when the app itself returns to the start: an
// asynchronous history.back() could arrive after the next photo and throw it away.
const HISTORY_MARK = { minusEins: true }
const isMarked = () => (history.state as typeof HISTORY_MARK | null)?.minusEins === true

function readCounter(): number {
  const count = Number(localStorage.getItem(COUNTER_KEY) ?? '0')
  return Number.isFinite(count) && count >= 0 ? count : 0
}

// Backend and photo preparation are passed in, so tests can replace them.
export default function App({ backend = realBackend(), prepare = preparePhoto }: Props) {
  const [state, setState] = useState<State>({ kind: 'start' })
  const [gone, setGone] = useState(readCounter)
  const [status, setStatus] = useState('') // read out by screen readers, not shown
  const camera = useRef<HTMLInputElement>(null)
  const gallery = useRef<HTMLInputElement>(null)
  const photoButton = useRef<HTMLButtonElement>(null)
  const loadingCard = useRef<HTMLParagraphElement>(null)
  const errorCard = useRef<HTMLElement>(null)
  const descriptionField = useRef<HTMLInputElement>(null)
  const returnedToStart = useRef(false)
  const errorTitle = useId()
  const errorText = useId()
  const descriptionId = useId()

  // Focus follows the content, so screen readers read what just appeared.
  useEffect(() => {
    if (state.kind === 'loading') loadingCard.current?.focus()
    if (state.kind === 'error') errorCard.current?.focus()
    if (state.kind === 'describe') descriptionField.current?.focus()
    if (state.kind === 'start' && returnedToStart.current) photoButton.current?.focus()
  }, [state.kind])

  // Away from the start there is one history entry, so "back" means "to the start".
  useEffect(() => {
    if (state.kind !== 'start' && !isMarked()) history.pushState(HISTORY_MARK, '')
  }, [state.kind])

  useEffect(() => {
    const back = () => {
      returnedToStart.current = true
      setState((current) => (current.kind === 'start' ? current : { kind: 'start' }))
    }
    window.addEventListener('popstate', back)
    return () => window.removeEventListener('popstate', back)
  }, [])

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

  function describe(description: string) {
    return run(() => backend.describe(description), () => void describe(description))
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
      const message = `${done} ${itemsGone(count)}.`
      setStatus(message)
      toStart(message)
    } else {
      setStatus(done)
      toStart()
    }
  }

  function toStart(done?: string) {
    returnedToStart.current = true
    setState({ kind: 'start', done })
  }

  function takePhoto() {
    toStart()
    camera.current?.click()
  }

  const photoInput = (ref: typeof camera, label: string, capture?: 'environment') => (
    // Opened by a button; capture opens the rear camera directly on a phone.
    <input
      ref={ref}
      aria-label={label}
      type="file"
      accept="image/*"
      capture={capture}
      hidden
      tabIndex={-1}
      onChange={(e) => {
        void photoSelected(e.target.files?.[0])
        e.target.value = ''
      }}
    />
  )

  return (
    <main>
      <header>
        <h1>Minus Eins</h1>
        <p className="counter">
          {/* The key restarts the animation on every new count. */}
          <span key={gone} className={gone > 0 ? 'bump' : undefined} aria-hidden="true">
            {gone} weg
          </span>
          <span className="visually-hidden">{itemsGone(gone)}</span>
        </p>
      </header>

      <p role="status" className="visually-hidden">
        {status}
      </p>

      {photoInput(camera, 'Foto machen', 'environment')}
      {photoInput(gallery, 'Foto aus der Galerie')}

      {state.kind === 'start' && (
        <>
          {state.done && (
            // Seen, not heard: the status line above already announces it.
            <p className="done" aria-hidden="true">
              <span className="done-mark">✓</span> Weg damit! {state.done}
            </p>
          )}
          <button
            ref={photoButton}
            type="button"
            className="primary large"
            onClick={() => camera.current?.click()}
          >
            Foto machen
          </button>
          <div className="buttons">
            <button type="button" onClick={() => gallery.current?.click()}>
              Aus der Galerie
            </button>
            <button type="button" onClick={() => setState({ kind: 'describe' })}>
              Beschreiben
            </button>
          </div>
          <p className="hint">
            Foto machen, Vorschlag bekommen: verkaufen, spenden oder richtig entsorgen.
          </p>
        </>
      )}

      {state.kind === 'describe' && (
        <form
          className="card"
          onSubmit={(e) => {
            e.preventDefault()
            const text = new FormData(e.currentTarget).get('description')
            void describe(String(text ?? '').trim())
          }}
        >
          <h2 id={descriptionId}>Was willst du loswerden?</h2>
          <input
            ref={descriptionField}
            aria-labelledby={descriptionId}
            name="description"
            type="text"
            required
            minLength={2}
            maxLength={DESCRIPTION_MAX}
            autoComplete="off"
            placeholder="zum Beispiel: alter Toaster, Kabel ab"
          />
          <div className="buttons">
            <button type="submit" className="primary">
              Vorschlag holen
            </button>
            <button type="button" onClick={() => toStart()}>
              Abbrechen
            </button>
          </div>
        </form>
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
          onDescribe={() => setState({ kind: 'describe' })}
          onCancel={() => toStart()}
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
