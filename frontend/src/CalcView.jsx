import { useEffect, useId, useRef, useState } from 'react'
import { amount, date } from './Helpers.jsx'
import { Alert, Bin, Check, Close, Pointer } from './Icons.jsx'
import { language } from './i18n.js'
import { Workbook } from './SheetPreview.jsx'

const GROUPS = [
  ['pay', 'Pay'],
  ['tax', 'Taxes and debts'],
  ['more', 'More'],
]
const VALUE = 'value' // the choice "one value for all rows"

/** 7.5 as people write it: 7,5 in Latvian and Russian. Both can be typed. */
export const typed = (v) => (language() === 'en' ? String(v) : String(v).replace('.', ','))
const place = (url) => url.replace(/^https?:\/\/(www\.)?/, '').split('/')[0]

/** A value that is sent when its field is left, so that typing is never disturbed. */
export function Value({ value, onSave, kind, focus, ...rest }) {
  const [draft, setDraft] = useState(null)
  const box = useRef(null)
  useEffect(() => setDraft(null), [value])
  useEffect(() => {
    if (focus) box.current.focus()
  }, [])
  const save = (v = draft) => {
    if (v !== null && v !== value) onSave(v)
  }
  const wait = useRef(0)
  useEffect(() => () => clearTimeout(wait.current), [])
  const change = (v) => {
    setDraft(v)
    clearTimeout(wait.current)
    if (kind === 'date' && v >= '2000') wait.current = setTimeout(() => save(v), 700) // chosen in the calendar, the field is not left
  }
  return (
    <input
      ref={box}
      type={kind === 'date' ? 'date' : 'text'}
      inputMode={kind === 'date' || kind === 'text' ? undefined : 'decimal'}
      value={draft ?? value}
      onChange={(e) => change(e.target.value)}
      onBlur={() => {
        clearTimeout(wait.current)
        save()
      }}
      onKeyDown={(e) => e.key === 'Enter' && save()}
      autoComplete="off"
      {...rest}
    />
  )
}

/** Where a part of the calculation comes from: a column, one value for all rows, or the usual rate */
export function Part({ f, view, send, busy }) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const missing = view.missing.includes(f.id)
  const choice = f.picks.length > 0
  const own = !choice && (open || f.value !== '')
  useEffect(() => setOpen(false), [f.col, f.value, view.calc])
  const set = (v) => {
    if (v === VALUE) setOpen(true)
    else {
      setOpen(false)
      if (v.startsWith('c')) return send({ do: 'field', field: f.id, column: Number(v.slice(1)) })
      send({ do: 'field', field: f.id, text: v.slice(1) })
    }
  }
  const unit = f.kind === 'percent' ? '%' : f.kind === 'money' ? 'EUR' : ''
  if (f.fixed && !choice)
    return (
      <div className="calc-part" data-missing={missing || undefined}>
        <label htmlFor={id} translate="no">{f.label}</label>
        <span className="calc-value">
          <Value id={id} kind={f.kind} value={typed(f.value)} disabled={busy} onSave={(text) => send({ do: 'field', field: f.id, text })} />
          {unit && <small translate="no">{unit}</small>}
        </span>
      </div>
    )
  return (
    <div className="calc-part" data-missing={missing || undefined}>
      <label htmlFor={id} translate="no">{f.label}</label>
      <select id={id} disabled={busy} value={open ? VALUE : f.col != null ? `c${f.col}` : own ? VALUE : choice ? `v${f.choice}` : 'v'} onChange={(e) => set(e.target.value)}>
        {choice ? (
          <optgroup label="For all rows">
            {f.picks.map(([k, name]) => (
              <option key={k} value={`v${k}`} translate="no">{name}</option>
            ))}
          </optgroup>
        ) : f.usual ? (
          <option value="v">{`Usual: ${f.usual}`}</option>
        ) : (
          <option value="v">{f.need ? 'Choose a column' : 'Not there'}</option>
        )}
        {!f.fixed && f.fits.length > 0 && (
          <optgroup label="From a column">
            {f.fits.map((c) => (
              <option key={c} value={`c${c}`} translate="no">{view.heads[c]}</option>
            ))}
          </optgroup>
        )}
        {!choice && <option value={VALUE}>One value for all rows</option>}
      </select>
      {own && (open || f.col == null) && (
        <span className="calc-value">
          <Value key={f.id} focus={open} kind={f.kind} value={typed(f.value)} disabled={busy} aria-labelledby={id} aria-label="Value for all rows" onSave={(text) => send({ do: 'field', field: f.id, text })} />
          {unit && <small translate="no">{unit}</small>}
        </span>
      )}
    </div>
  )
}

export function Rates({ view, send, busy }) {
  const shown = (r) => (r.unit === '%' ? '%' : r.unit === 'EUR' ? 'EUR' : '')
  return (
    <section className="calc-box" data-wide={view.rates.length > 3 || undefined}>
      <header>
        <h2>Rates</h2>
        <button type="button" className="link" disabled={busy} onClick={() => send({ do: 'check' })}>
          Check now
        </button>
      </header>
      {view.at ? (
        <p className="note" data-ok={!view.offline || undefined}>
          {view.offline ? <Alert width={14} height={14} /> : <Check width={14} height={14} />}
          <span>{view.offline ? `Not every source could be reached. Last check: ${date(view.at)}` : `Compared with the official sources on ${date(view.at)}`}</span>
        </p>
      ) : (
        <p className="note">
          <Alert width={14} height={14} />
          <span>The official sources were not reached yet. These are the rates Klade came with.</span>
        </p>
      )}
      <ul className="calc-rates">
        {view.rates.map((r) => (
          <li key={r.key}>
            <span translate="no">{r.label}</span>
            <span className="calc-value">
              <Value kind="number" value={typed(r.value)} disabled={busy} aria-label={r.label} translate="no" onSave={(text) => send({ do: 'rate', field: r.key, text })} />
              <small translate="no">{shown(r)}</small>
            </span>
            <small>
              {r.how === 'own' ? (
                <button type="button" className="link" disabled={busy} onClick={() => send({ do: 'rate', field: r.key, text: '' })}>
                  {`Your value. Back to ${typed(r.usual)}`}
                </button>
              ) : (
                <>
                  <a href={r.source} target="_blank" rel="noreferrer" translate="no">{place(r.source)}</a>
                  <span>{r.how === 'checked' ? `checked ${date(r.at)}` : `as of ${date(r.at)}`}</span>
                </>
              )}
            </small>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Own columns, written like in Excel but with the names of the columns */
function Own({ view, send, busy }) {
  const [name, setName] = useState('')
  const [text, setText] = useState('')
  const [kind, setKind] = useState('money')
  const box = useRef(null)
  const sent = useRef(null)
  useEffect(() => {
    if (sent.current != null && view.own.length > sent.current) {
      setName('')
      setText('')
    }
    if (!busy) sent.current = null
  }, [view.own.length, busy])
  const put = (h) => {
    const at = box.current.selectionStart ?? text.length
    const next = `${text.slice(0, at)}[${h}]${text.slice(box.current.selectionEnd ?? at)}`
    setText(next)
    box.current.focus()
    requestAnimationFrame(() => box.current && box.current.setSelectionRange(at + h.length + 2, at + h.length + 2))
  }
  const add = () => {
    if (!text.trim() || busy) return
    sent.current = view.own.length
    send({ do: 'own', key: name, text, kind })
  }
  return (
    <section className="calc-box">
      <header>
        <h2>Own columns</h2>
      </header>
      {view.own.length > 0 && (
        <ul className="calc-own">
          {view.own.map((o, i) => (
            <li key={`${o.name}-${i}`}>
              <span translate="no">
                <b translate="no">{o.name}</b> = {o.formula}
              </span>
              <button type="button" className="icon-btn" disabled={busy} onClick={() => send({ do: 'drop', n: i })} aria-label={`Remove ${o.name}`} title="Remove">
                <Bin width={15} height={15} />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="calc-new">
        <input value={name} maxLength={40} onChange={(e) => setName(e.target.value)} placeholder="Name of the column" aria-label="Name of the column" autoComplete="off" />
        <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Show as">
          <option value="money">Amount</option>
          <option value="percent">Percent</option>
        </select>
        <input ref={box} value={text} maxLength={400} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && add()} placeholder="[Price] * [Quantity]" aria-label="Formula" autoComplete="off" spellCheck={false} />
        <button type="button" className="btn" disabled={busy || !text.trim()} onClick={add}>
          Add
        </button>
      </div>
      <div className="calc-names" role="group" aria-label="Put a column into the formula">
        {view.names.map((h) => (
          <button key={h} type="button" onClick={() => put(h)} translate="no" title={`[${h}]`}>
            {h}
          </button>
        ))}
      </div>
    </section>
  )
}

/** A calculation: on the left what it is made of, on the right what comes out. */
export default function CalcView({ job, view, send, busy }) {
  const id = useId()
  const first = view.fields.filter((f) => f.need || f.col != null || f.value !== '' || (f.picks.length > 0 && f.fixed) || view.missing.includes(f.id))
  const rest = view.fields.filter((f) => !first.includes(f))
  const about = view.calcs.find((c) => c.id === view.calc)
  const columns = view.heads.map((h, i) => [h, i]).filter(([, i]) => view.kinds[i] !== 'number')
  return (
    <div className="calc">
      <div className="calc-side">
        <section className="calc-box">
          <label className="calc-head" htmlFor={`${id}-calc`}>Calculation</label>
          <select id={`${id}-calc`} className="calc-which" value={view.calc} disabled={busy} onChange={(e) => send({ do: 'calc', text: e.target.value })}>
            {!view.calc && <option value="">Choose a calculation</option>}
            {GROUPS.map(([g, name]) => (
              <optgroup key={g} label={name}>
                {view.calcs.filter((c) => c.group === g).map((c) => (
                  <option key={c.id} value={c.id} translate="no">{c.name}</option>
                ))}
              </optgroup>
            ))}
          </select>
          {about && <p className="note" translate="no">{about.about}</p>}
          {view.tables.length > 1 && (
            <div className="calc-part">
              <label htmlFor={`${id}-table`}>Table</label>
              <select id={`${id}-table`} value={view.table} disabled={busy} onChange={(e) => send({ do: 'table', n: Number(e.target.value) })}>
                {view.tables.map((t, i) => (
                  <option key={i} value={i} translate="no">{t}</option>
                ))}
              </select>
            </div>
          )}
          {view.period && (
            <div className="calc-part">
              <label htmlFor={`${id}-day`}>{view.period === 'month' ? 'Month' : 'As of'}</label>
              <Value key={view.period} id={`${id}-day`} kind="date" type={view.period === 'month' ? 'month' : 'date'} value={view.period === 'month' ? view.day.slice(0, 7) : view.day} disabled={busy} onSave={(v) => v && send({ do: 'day', text: view.period === 'month' ? `${v}-01` : v })} />
            </div>
          )}
          {first.map((f) => (
            <Part key={`${view.calc}-${f.id}`} f={f} view={view} send={send} busy={busy} />
          ))}
          {rest.length > 0 && (
            <details className="calc-more">
              <summary>{rest.length === 1 ? '1 more field' : `${rest.length} more fields`}</summary>
              {rest.map((f) => (
                <Part key={`${view.calc}-${f.id}`} f={f} view={view} send={send} busy={busy} />
              ))}
            </details>
          )}
          <div className="calc-part">
            <label htmlFor={`${id}-by`}>Totals by</label>
            <select id={`${id}-by`} value={view.by ?? -1} disabled={busy} onChange={(e) => send({ do: 'by', column: Number(e.target.value) })}>
              <option value={-1}>No extra sheet</option>
              {columns.map(([h, i]) => (
                <option key={i} value={i} translate="no">{h}</option>
              ))}
            </select>
          </div>
        </section>
      </div>
      <div className="calc-result" aria-busy={busy || undefined}>
        {view.error ? (
          <p className="notice" data-tone="error" role="alert">
            <Alert width={16} height={16} />
            <span>{view.error}</span>
          </p>
        ) : !view.calc && !view.own.length && view.by == null ? (
          <section className="calc-list">
            <h2>What should be calculated?</h2>
            {GROUPS.map(([g, name]) => (
              <div key={g}>
                <h3>{name}</h3>
                <div>
                  {view.calcs.filter((c) => c.group === g).map((c) => (
                    <button key={c.id} type="button" disabled={busy} onClick={() => send({ do: 'calc', text: c.id })}>
                      <b translate="no">{c.name}</b>
                      <span translate="no">{c.about}</span>
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </section>
        ) : view.missing.length > 0 ? (
          <p className="notice" data-tone="warn">
            <Pointer width={16} height={16} />
            <span>
              <span>Still missing: </span>
              <b translate="no">{view.missing.map((m) => (view.fields.find((f) => f.id === m) || { label: m }).label).join(', ')}</b>
            </span>
          </p>
        ) : !job.result ? (
          <p className="notice" data-tone="warn">
            <Pointer width={16} height={16} />
            <span>{view.calc === 'sum' ? 'Choose the column under “Totals by”.' : 'Write a formula under “Own columns”.'}</span>
          </p>
        ) : null}
        {view.sums.length > 0 && (
          <dl className="calc-sums">
            {view.sums.map((s) => (
              <div key={s.label}>
                <dt translate="no">{s.label}</dt>
                <dd translate="no">{s.kind === 'money' ? amount(s.value) : typed(s.value)}</dd>
              </div>
            ))}
          </dl>
        )}
        {view.notes.length > 0 && (
          <ul className="calc-notes">
            {view.notes.map((n) => (
              <li key={n} translate="no">{n}</li>
            ))}
          </ul>
        )}
        <Workbook job={job} />
        <div className="calc-under">
          {view.rates.length > 0 && <Rates view={view} send={send} busy={busy} />}
          <Own view={view} send={send} busy={busy} />
        </div>
      </div>
    </div>
  )
}
