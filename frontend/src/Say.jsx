import { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { Alert, Check, Close, Speech } from './Icons.jsx'
import { ART, JOBS, kindOf } from './Start.jsx'

const STEP = { proof: 'Correct mistakes', excel: 'Make an Excel file', pdf: 'Make a PDF', summarize: 'Make slides', write: 'Write a new file', ask: 'Look for the answer' }
const nameOf = (s) => (s.job === 'translate' ? `Translate into ${s.language}` : STEP[s.job] || (JOBS.find((j) => j.id === s.job) || {}).name || s.job)
const artOf = (s) => ART[s.job === 'translate' ? 'proof' : s.job]

/** "Hide the names, then translate it to English": the steps are shown first, and nothing starts before a click. */
export default function Say({ files, text, pasting, ready, busy, onOpenSettings, onRun }) {
  const [said, setSaid] = useState('')
  const [plan, setPlan] = useState(null) // { steps, cannot, problem }
  const [thinking, setThinking] = useState(false)
  const [error, setError] = useState('')
  const go = useRef(null)
  const asked = useRef(0)
  useEffect(() => {
    asked.current += 1
    setPlan(null)
    setError('')
  }, [files.map((f) => f.name).join('|'), pasting])
  useEffect(() => {
    if (plan && plan.steps.length && !plan.problem && go.current) go.current.focus()
  }, [plan])

  const think = async () => {
    if (!said.trim() || thinking || busy) return
    const n = ++asked.current
    setPlan(null)
    setError('')
    setThinking(true)
    try {
      const list = pasting && text.trim() ? [{ name: 'text.txt', kind: 'text' }] : files.map((f) => ({ name: f.name, kind: kindOf(f) }))
      const got = await api.plan(said, list)
      if (n === asked.current) setPlan(got)
    } catch (e) {
      if (n === asked.current && e.message !== 'Stopped') setError(e.message)
    } finally {
      setThinking(false)
    }
  }
  const drop = (i) => {
    const steps = plan.steps.filter((_, k) => k !== i)
    setPlan(steps.length ? { ...plan, steps, problem: '' } : null)
  }
  const wish = (i, text) => setPlan({ ...plan, steps: plan.steps.map((s, k) => (k === i ? { ...s, wish: text } : s)) })
  return (
    <section className="say" aria-label="Just say it">
      <form
        onSubmit={(e) => {
          e.preventDefault()
          think()
        }}
      >
        <Speech width={20} height={20} />
        <input
          value={said}
          maxLength={2000}
          placeholder="Or just say it: hide the names, then translate it into English"
          aria-label="What do you want to do?"
          onChange={(e) => {
            setSaid(e.target.value)
            setPlan(null)
            setError('')
          }}
        />
        {thinking ? (
          <button type="button" className="btn ghost" onClick={() => api.stopPlan().catch(() => {})}>
            Stop
          </button>
        ) : (
          <button type="submit" className="btn primary" disabled={!said.trim() || busy}>
            Show the steps
          </button>
        )}
      </form>
      {thinking && (
        <p className="note" role="status">
          Thinking about the steps
        </p>
      )}
      {plan && plan.steps.length > 0 && (
        <div className="say-plan">
          <ol>
            {plan.steps.map((s, i) => (
              <li key={i}>
                <svg viewBox="0 0 64 40" aria-hidden="true">
                  {artOf(s)}
                </svg>
                <span>
                  <b>{nameOf(s)}</b>
                  {s.wish && <input value={s.wish} maxLength={1000} translate="no" aria-label="What is special about this step" onChange={(e) => wish(i, e.target.value)} />}
                </span>
                <button type="button" className="icon-btn" onClick={() => drop(i)} aria-label="Leave this step out" title="Leave this step out">
                  <Close width={16} height={16} />
                </button>
              </li>
            ))}
          </ol>
          {plan.problem && (
            <p className="notice" data-tone="warn">
              <Alert width={16} height={16} />
              <span>{plan.problem}</span>
            </p>
          )}
          <div className="row">
            <button ref={go} type="button" className="btn primary" disabled={!!plan.problem || busy} onClick={() => onRun(plan.steps)}>
              Start
            </button>
            <button type="button" className="btn ghost" onClick={() => setPlan(null)}>
              Cancel
            </button>
          </div>
        </div>
      )}
      {plan && plan.steps.length === 0 && (
        <p className="notice" data-tone="warn">
          <Alert width={16} height={16} />
          {plan.cannot && plan.cannot !== 'no model' ? (
            <span translate="no">{plan.cannot}</span>
          ) : plan.cannot === 'no model' ? (
            <span>
              Without AI only short wishes work, for example: hide names, then make a PDF.{' '}
              <button type="button" className="link" onClick={onOpenSettings}>
                Open settings
              </button>
            </span>
          ) : (
            <span>Klade did not understand this. Say it in other words, or pick a job below.</span>
          )}
        </p>
      )}
      {error && (
        <p className="notice" data-tone="error" role="alert">
          <Alert width={16} height={16} />
          <span>{error}</span>
        </p>
      )}
      {!ready && !plan && said.trim() && !thinking && <p className="note">Without AI only short wishes work, for example: hide names, then make a PDF.</p>}
    </section>
  )
}

/** Where a chain of jobs is. A finished step opens again with a click. */
export function Steps({ chain, busy, onShow, onAgain, onStop }) {
  const { steps, at, status, shown, error } = chain
  const running = status === 'run'
  const last = chain.jobs.length - 1
  return (
    <nav className="steps" aria-label="Steps">
      <ol>
        {steps.map((s, i) => {
          const done = i < at || (i === at && status === 'done')
          return (
            <li key={i} data-state={done ? 'done' : i === at ? status : undefined} aria-current={i === shown ? 'step' : undefined}>
              <button type="button" disabled={running || busy || !done || i === shown} onClick={() => onShow(i)}>
                {done ? <Check width={16} height={16} /> : <span>{i + 1}</span>}
                <b>{nameOf(s)}</b>
              </button>
            </li>
          )
        })}
      </ol>
      {running && (
        <button type="button" className="btn ghost" onClick={onStop}>
          Stop
        </button>
      )}
      {!running && shown < steps.length - 1 && shown <= last && (
        <button type="button" className="btn ghost" disabled={busy} onClick={onAgain}>
          {status === 'done' ? 'Do the next steps again' : 'Go on with the next step'}
        </button>
      )}
      {error && (
        <p className="notice" data-tone="error" role="alert">
          <Alert width={16} height={16} />
          <span>{error}</span>
        </p>
      )}
    </nav>
  )
}

