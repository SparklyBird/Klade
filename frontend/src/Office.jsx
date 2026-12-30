import { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { PagePanel } from './CheckView.jsx'
import { bytes } from './format.js'
import { Choice, EditCell, Line, NONE, Tick, amount, date, onEnter } from './Helpers.jsx'
import { Alert, Bin, Copy, Page } from './Icons.jsx'

/** A sentence of a file with the place it stands at. A click shows it on the page. */
export function Quote({ place, on, onClick, several }) {
  if (!place) return null
  return (
    <button type="button" className="talk-place" aria-pressed={on} onClick={onClick}>
      <q translate="no">{place.quote}</q>
      <small>
        {several && <span translate="no">{place.file} </span>}
        {place.page ? <span>{`page ${place.page}`}</span> : place.heading ? <span translate="no">{place.heading}</span> : null}
      </small>
    </button>
  )
}

export const mark = (id, place, title) => ({ id, own: true, title: title || (place && place.quote) || '', page: place && place.leaf, box: place && place.box, level: 'look' })

/* ---- receipts -------------------------------------------------------------------------------------------- */
const RECEIPT = [
  ['date', 'Date'],
  ['shop', 'Shop'],
  ['what', 'What'],
]

export function Receipts({ job, view, send, busy }) {
  const [at, setAt] = useState(0)
  const { rows, names, cats } = view
  const most = Math.max(...cats.map(([, v]) => v), 1)
  const found = rows.map((r, i) => ({ id: i, own: true, title: r.file, page: r.leaf, box: r.box, level: 'look' }))
  const now = found[Math.min(at, rows.length - 1)] || null
  return (
    <div className="check office-receipts" data-pages={view.pages || undefined}>
      <div className="helper-sums">
        <dl>
          <div>
            <dt>Spent</dt>
            <dd translate="no">{amount(view.total)}</dd>
          </div>
          <div>
            <dt>VAT in it</dt>
            <dd translate="no">{amount(view.vat)}</dd>
          </div>
        </dl>
        <div className="helper-table">
          <table>
            <thead>
              <tr>
                {RECEIPT.map(([f, name]) => (
                  <th key={f}>{name}</th>
                ))}
                <th>Category</th>
                <th data-right>VAT</th>
                <th data-right>Total</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={`${r.file}-${r.page}-${i}`} data-on={i === at || undefined} onClick={() => setAt(i)}>
                  {RECEIPT.map(([f, name]) => (
                    <EditCell key={f} value={f === 'date' ? date(r.date) : r[f] || ''} why={r.why[f]} busy={busy} label={name} onSave={(text) => send({ do: 'set', row: i, field: f, text })} />
                  ))}
                  <td data-why={r.by ? undefined : true}>
                    <select value={r.category} disabled={busy} translate="no" aria-label="Category" onChange={(e) => send({ do: 'category', row: i, category: e.target.value })}>
                      {Object.entries(names).map(([k, name]) => (
                        <option key={k} value={k} translate="no">
                          {name}
                        </option>
                      ))}
                    </select>
                  </td>
                  <EditCell value={amount(r.vat)} right busy={busy} label="VAT" onSave={(text) => send({ do: 'set', row: i, field: 'vat', text })} />
                  <EditCell value={amount(r.total)} right why={r.why.total} busy={busy} label="Total" onSave={(text) => send({ do: 'set', row: i, field: 'total', text })} />
                  <td>
                    <button type="button" className="icon-btn" disabled={busy || rows.length < 2} onClick={() => send({ do: 'drop', row: i })} aria-label="Remove this row" title="Remove this row">
                      <Bin width={16} height={16} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="note">Click a value to change it. Klade remembers the category of every shop.</p>
        {cats.length > 1 && (
          <>
            <h2>By category</h2>
            <ul className="helper-bars">
              {cats.map(([k, v]) => (
                <li key={k}>
                  <span translate="no">{names[k]}</span>
                  <b translate="no">{amount(v)}</b>
                  <i style={{ width: `${Math.max(1, (100 * v) / most)}%` }} aria-hidden="true" />
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
      {view.pages && <PagePanel job={job} found={now ? [now] : NONE} now={now} count={view.leaves} onPick={() => {}} />}
    </div>
  )
}

/* ---- accounts --------------------------------------------------------------------------------------------- */
const SIDE = { buy: 'Bought', sell: 'Sold', out: 'Paid', in: 'Received' }
const FIXED = [
  ['bank', 'Bank account'],
  ['suppliers', 'Suppliers'],
  ['buyers', 'Customers'],
  ['vat', 'VAT'],
  ['sales', 'Sales'],
]

/** A list can have hundreds of accounts, so the others come when somebody is about to choose. */
function Account({ value, accounts, busy, label, onChange }) {
  const [open, setOpen] = useState(false)
  const show = () => setOpen(true)
  const some = open ? accounts : accounts.filter(([a]) => a === value)
  return (
    <select value={value} disabled={busy} translate="no" aria-label={label} onPointerEnter={show} onFocus={show} onChange={(e) => onChange(e.target.value)}>
      {!value && (
        <option value="" disabled>
          Choose
        </option>
      )}
      {some.map(([a, name]) => (
        <option key={a} value={a} translate="no">
          {`${a} ${name}`}
        </option>
      ))}
    </select>
  )
}

export function Accounts({ view, send, busy }) {
  const [all, setAll] = useState(false)
  const { rows, accounts, fixed } = view
  const shown = all ? rows : rows.slice(0, 60)
  return (
    <div>
      <div className="row office-top">
        <button type="button" className="btn primary" disabled={busy || !rows.some((r) => r.account && !r.ok)} onClick={() => send({ do: 'all' })}>
          All of them are right
        </button>
        <p className="note">These are proposals. What you confirm or change, Klade remembers for this partner.</p>
      </div>
      <div className="helper-table">
        <table>
          <thead>
            <tr>
              <th>Right</th>
              <th>Date</th>
              <th>Partner</th>
              <th>Document</th>
              <th />
              <th data-right>Amount</th>
              <th>Account</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.row}>
                <td>
                  <Tick on={r.ok} busy={busy || !r.account} onChange={() => send({ do: 'ok', row: r.row })} label="This account is right" />
                </td>
                <td translate="no">{date(r.date)}</td>
                <td translate="no">{r.party}</td>
                <td className="helper-file" translate="no" title={r.what}>
                  {r.what}
                </td>
                <td>
                  {r.side === 'buy' || r.side === 'sell' ? (
                    <button type="button" className="office-side" disabled={busy} onClick={() => send({ do: 'side', row: r.row })} title="Click when it is the other way round">
                      {SIDE[r.side]}
                    </button>
                  ) : (
                    SIDE[r.side]
                  )}
                </td>
                <td data-right translate="no">
                  {amount(r.total)}
                </td>
                <td className="office-account" data-why={r.account ? undefined : true}>
                  <Account value={r.account} accounts={accounts} busy={busy} label="Account" onChange={(text) => send({ do: 'account', row: r.row, text })} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {shown.length < rows.length && (
        <button type="button" className="btn ghost" onClick={() => setAll(true)}>
          Show all {rows.length}
        </button>
      )}
      <details className="helper-left office-fixed">
        <summary>The other side of each entry</summary>
        <div className="helper-form">
          {FIXED.map(([k, name]) => (
            <label key={k} className="field">
              <span className="label">{name}</span>
              <Account value={fixed[k]} accounts={accounts} busy={busy} label={name} onChange={(text) => send({ do: 'fixed', field: k, text })} />
            </label>
          ))}
        </div>
      </details>
      {view.list ? (
        <p className="note">
          Your own list of accounts is used: <span translate="no">{view.list}</span>{' '}
          <button type="button" className="link" disabled={busy} onClick={() => send({ do: 'forget' })}>
            Use the usual numbers again
          </button>
        </p>
      ) : (
        <p className="note">These are the usual numbers in Latvia. To use your own list, add it once as Excel or CSV together with the other files. Klade remembers it.</p>
      )}
    </div>
  )
}

/* ---- why the numbers changed -------------------------------------------------------------------------------- */
const BY = { gap: 'You have to write this', klade: 'Calculated by Klade', report: 'From your report', ai: 'Worded by the AI', user: 'Your own words' }

function ReportPart({ p, send, busy, onFlow, working }) {
  const [draft, setDraft] = useState(null)
  if (draft !== null)
    return (
      <form
        className="office-part"
        onSubmit={(e) => {
          e.preventDefault()
          if (draft.trim() && draft !== p.text) send({ do: 'text', n: p.n, text: draft })
          setDraft(null)
        }}
      >
        <h3 translate="no">{p.title}</h3>
        <textarea autoFocus translate="no" value={draft} rows={Math.min(14, 3 + Math.ceil(draft.length / 70))} onChange={(e) => setDraft(e.target.value)} aria-label={p.title} />
        <div className="row">
          <button type="submit" className="btn primary">
            Use
          </button>
          <button type="button" className="btn ghost" onClick={() => setDraft(null)}>
            Cancel
          </button>
        </div>
      </form>
    )
  return (
    <div className="office-part" data-off={p.off || undefined} data-gap={(p.gaps.length > 0 && !p.off) || undefined}>
      <h3>
        <span translate="no">{p.title}</span>
        <small>{BY[p.by]}</small>
      </h3>
      {!p.off && p.text.split('\n').map((x, i) => <p key={i} translate="no">{pieces(x)}</p>)}
      <span className="row">
        {!p.off && (
          <button type="button" className="link" disabled={busy} onClick={() => setDraft(p.text)}>
            {p.gaps.length > 0 ? 'Write it' : 'Change the words'}
          </button>
        )}
        {!p.off && p.by !== 'gap' && (
          <button type="button" className="link" disabled={busy || working} onClick={onFlow}>
            Let the AI word it
          </button>
        )}
        {!p.off && (p.by === 'ai' || p.by === 'user') && (
          <button type="button" className="link" disabled={busy} onClick={() => send({ do: 'back', n: p.n })}>
            As it was
          </button>
        )}
        <button type="button" className="link" disabled={busy} onClick={() => send({ do: 'off', n: p.n })}>
          {p.off ? 'Take it in again' : 'Leave it out'}
        </button>
      </span>
    </div>
  )
}

/** What stands in brackets is still to be written. */
const pieces = (text) => text.split(/(\[[^[\]]{2,}\])/).map((x, i) => (i % 2 ? <mark key={i} translate="no">{x}</mark> : x))

export function Explain({ job, view, send, busy }) {
  const [at, setAt] = useState(null)
  const { facts, bridge, parts, why, heads, result, helping } = view
  const most = Math.max(...bridge.map((x) => Math.abs(x.effect)), 1)
  const places = [...facts.map((f, i) => mark(`f${i}`, f.place, f.name)), ...bridge.map((b, i) => mark(`b${i}`, b.place, b.name)), ...why.places.map((p, i) => mark(`w${i}`, p))]
  const now = places.find((p) => p.id === at && p.page) || null
  const working = !!helping && helping.status === 'working'
  return (
    <div className="check" data-pages={view.pages || undefined}>
      <div className="office-explain">
        {result && (
          <h2>
            {result.now >= result.before ? 'The result went up' : 'The result went down'} <span translate="no">{result.shown}</span>
          </h2>
        )}
        {why.text && (
          <div className="talk-one">
            {why.text.split('\n').map((x, i) => (
              <p key={i} translate="no">
                {x}
              </p>
            ))}
            {why.places.map((p, i) => (
              <Quote key={i} place={p} on={at === `w${i}`} onClick={() => setAt(`w${i}`)} several={false} />
            ))}
          </div>
        )}
        {bridge.length > 0 && (
          <>
            <h3>What each line did to the result</h3>
            <ul className="office-bridge">
              {bridge.slice(0, 10).map((b, i) => (
                <li key={i}>
                  <button type="button" data-up={b.effect > 0 || undefined} aria-pressed={at === `b${i}`} onClick={() => setAt(`b${i}`)}>
                    <span translate="no">{b.name}</span>
                    <i aria-hidden="true">
                      <i style={{ width: `${Math.max(1, (50 * Math.abs(b.effect)) / most)}%` }} />
                    </i>
                    <b translate="no">{b.shown}</b>
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
        <div className="helper-table">
          <table>
            <thead>
              <tr>
                <th>Figure</th>
                <th data-right translate="no">
                  {heads[0]}
                </th>
                <th data-right translate="no">
                  {heads[1]}
                </th>
                <th data-right>Change</th>
              </tr>
            </thead>
            <tbody>
              {facts.map((f, i) => (
                <tr key={f.key} data-on={at === `f${i}` || undefined} onClick={() => f.place && setAt(`f${i}`)}>
                  <td translate="no">{f.name}</td>
                  <td data-right translate="no">
                    {f.shown[0]}
                  </td>
                  <td data-right translate="no">
                    {f.shown[1]}
                  </td>
                  <td data-right translate="no">
                    {f.change}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {parts.length > 0 && (
          <>
            <h2>Draft of the management report</h2>
            <p className="note">{view.gaps > 0 ? 'What is marked only you can know. Write it here, or in Word.' : 'Read it before you use it.'}</p>
            {working && (
              <p className="note" aria-live="polite">
                {helping.message}
              </p>
            )}
            {parts.map((p) => (
              <ReportPart key={`${job.version}-${p.n}`} p={p} send={send} busy={busy} working={working} onFlow={() => send({ do: 'flow', n: p.n })} />
            ))}
          </>
        )}
      </div>
      {view.pages && <PagePanel job={job} found={now ? [now] : NONE} now={now} count={view.leaves} onPick={() => {}} />}
    </div>
  )
}

/* ---- a contract in plain words ------------------------------------------------------------------------------- */
export function Contract({ job, view, send, busy }) {
  const flagged = view.rows.filter((r) => r.whys.length > 0)
  const [only, setOnly] = useState(flagged.length > 0)
  const [at, setAt] = useState(() => (flagged[0] || view.rows[0]).n)
  const shown = only && flagged.length > 0 ? flagged : view.rows
  const found = view.rows.map((r) => mark(r.n, r.place))
  const now = found.find((f) => f.id === at) || null
  return (
    <div className="check" data-pages={view.pages || undefined}>
      <div className="check-list">
        {flagged.length > 0 && (
          <div className="helper-tabs">
            <Choice
              name="Show"
              options={[
                [true, `Look at this: ${flagged.length}`],
                [false, `Everything: ${view.rows.length}`],
              ]}
              value={only}
              onChange={setOnly}
            />
          </div>
        )}
        {view.order
          .filter((t) => shown.some((r) => r.topic === t))
          .map((t) => (
            <section key={t} className="office-topic">
              <h2 translate="no">{view.topics[t]}</h2>
              {shown
                .filter((r) => r.topic === t)
                .map((r) => (
                  <article key={r.n} className="office-clause" data-off={r.off || undefined} data-on={r.n === at || undefined}>
                    <Tick on={!r.off} busy={busy} onChange={() => send({ do: 'off', n: r.n })} label="Into the summary" />
                    <div>
                      {r.plain && <Line value={r.plain} busy={busy} label="In plain words" onSave={(text) => send({ do: 'text', n: r.n, text })} />}
                      {r.whys.map((w) => (
                        <p key={w} className="office-why">
                          <Alert width={15} height={15} />
                          <span translate="no">{w}</span>
                        </p>
                      ))}
                      <Quote place={r.place} on={r.n === at} onClick={() => setAt(r.n)} several={view.names.length > 1} />
                      {r.whys.length > 0 && (
                        <button type="button" className="link" disabled={busy} onClick={() => send({ do: 'fine', n: r.n })}>
                          This is fine
                        </button>
                      )}
                    </div>
                  </article>
                ))}
            </section>
          ))}
        {view.missing.length > 0 && (
          <p className="notice" data-tone="warn">
            <Alert width={16} height={16} />
            <span>
              The contract says nothing about: <span translate="no">{view.missing.map((k) => view.topics[k].toLowerCase()).join(', ')}</span>
            </span>
          </p>
        )}
        <p className="note">This is no legal advice. For a contract that matters, ask a lawyer.</p>
      </div>
      {view.pages && <PagePanel job={job} found={found.filter((f) => f.id === at)} now={now} count={view.leaves} onPick={() => {}} />}
    </div>
  )
}

/* ---- a form ----------------------------------------------------------------------------------------------------- */
const FROM = { rules: 'Found in your files', ai: 'Found by the AI', hand: 'Your own words', own: 'From your last invoice' }

export function FormView({ job, view, send, busy }) {
  const [only, setOnly] = useState(false)
  const [at, setAt] = useState(0)
  const shown = only ? view.fields.filter((f) => !f.value && f.kind !== 'tick') : view.fields
  const found = view.fields.map((f) => ({ id: f.n, own: true, title: f.label, page: f.leaf, box: f.box, level: 'look' }))
  const now = found.find((f) => f.id === at) || null
  return (
    <div className="check" data-pages>
      <div>
        {view.left > 0 && view.filled > 0 && (
          <div className="helper-tabs">
            <Choice
              name="Show"
              options={[
                [false, `All ${view.fields.length}`],
                [true, `Empty: ${view.left}`],
              ]}
              value={only}
              onChange={setOnly}
            />
          </div>
        )}
        <ul className="office-form">
          {shown.map((f) => (
            <li key={f.n} data-on={f.n === at || undefined} data-gap={(!f.value && f.kind !== 'tick') || undefined} onFocus={() => setAt(f.n)}>
              {f.kind === 'tick' ? (
                <label className="helper-tick">
                  <Tick on={!!f.value} busy={busy} onChange={() => send({ do: 'tick', n: f.n })} />
                  <span translate="no">{f.label}</span>
                </label>
              ) : (
                <Answer f={f} busy={busy} send={send} />
              )}
              {f.value && f.kind !== 'tick' && (
                <small>
                  {FROM[f.by]}
                  {f.place && (
                    <>
                      {': '}
                      <q translate="no">{f.place.quote}</q> <span translate="no">{f.place.file}</span>
                      {f.place.page ? <span>{`, page ${f.place.page}`}</span> : null}
                    </>
                  )}
                </small>
              )}
            </li>
          ))}
        </ul>
        {only && shown.length === 0 && <p className="note">Every place is filled in.</p>}
        <p className="note">Signatures stay empty. Compare the form before you send it.</p>
      </div>
      <PagePanel job={job} found={now ? [now] : NONE} now={now} onPick={() => {}} />
    </div>
  )
}

function Answer({ f, busy, send }) {
  const [draft, setDraft] = useState(f.value)
  useEffect(() => setDraft(f.value), [f.value])
  const done = () => draft.trim() !== f.value && send({ do: 'text', n: f.n, text: draft })
  return (
    <label className="field">
      <span className="label" translate={f.label[0] === '#' ? undefined : 'no'}>
        {f.label === '#date' ? 'Date' : f.label[0] === '#' ? `Place ${f.label.slice(1)}, without a name` : f.label}
      </span>
      <input
        value={draft}
        disabled={busy && draft === f.value}
        maxLength={1000}
        placeholder={f.kind === 'date' ? 'For example 31.12.2025' : undefined}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={done}
        onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
      />
    </label>
  )
}

/* ---- names for files ---------------------------------------------------------------------------------------------- */
const PARTS = [
  ['date', 'Date'],
  ['kind', 'Kind'],
  ['who', 'Partner'],
  ['what', 'What it is'],
  ['number', 'Number'],
  ['amount', 'Amount'],
]
const FOLDERS = [
  ['', 'None'],
  ['kind', 'By kind'],
  ['month', 'By month'],
  ['year', 'By year'],
  ['who', 'By partner'],
]

export function Names({ view, send, busy }) {
  const { rows, parts, folder } = view
  return (
    <div>
      <div className="helper-form office-names">
        <div className="field">
          <span className="label">The names have</span>
          <div className="office-chips">
            {PARTS.map(([k, name]) => (
              <label key={k}>
                <Tick on={parts.includes(k)} busy={busy} onChange={() => send({ do: 'part', field: k })} />
                <span>{name}</span>
              </label>
            ))}
          </div>
        </div>
        <div className="field">
          <span className="label">Folders</span>
          <Choice name="Folders" options={FOLDERS} value={folder} disabled={busy} onChange={(kind) => send({ do: 'folder', kind })} />
        </div>
      </div>
      <div className="helper-table">
        <table>
          <thead>
            <tr>
              <th>New name</th>
              <th>Old name</th>
              {folder && <th>Folder</th>}
              <th>Kind</th>
              <th>Rename</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.n} data-off={r.off || undefined}>
                <EditCell value={r.name} busy={busy} label="New name" onSave={(text) => send({ do: 'name', n: r.n, text })} />
                <td className="helper-file" translate="no" title={r.old}>
                  {r.old}
                </td>
                {folder && <td translate="no">{r.folder}</td>}
                <td>
                  <span translate="no">{view.kinds[r.kind] || ''}</span>
                  {r.same && (
                    <small className="helper-why">
                      The same file as <span translate="no">{r.same}</span>
                    </small>
                  )}
                </td>
                <td>
                  <Tick on={!r.off} busy={busy} onChange={() => send({ do: 'off', n: r.n })} label="Rename" />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="note">Your own files stay where they are. Open puts copies with the new names into Documents, Klade.</p>
    </div>
  )
}

/* ---- an e-mail and its answer ----------------------------------------------------------------------------------------- */
const TONES = [
  ['polite', 'Polite'],
  ['short', 'Short'],
  ['warm', 'Friendly'],
]

export function Mail({ job, view, send, busy }) {
  const [draft, setDraft] = useState(view.text)
  const [wish, setWish] = useState('')
  const [copied, setCopied] = useState(false)
  const area = useRef(null)
  const { helping } = view
  const working = !!helping && helping.status === 'working'
  useEffect(() => setDraft(view.text), [job.version])
  useEffect(() => {
    const el = area.current
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight + 4, 620)}px`
  }, [draft])
  const save = () => draft.trim() && draft !== view.text && send({ do: 'text', text: draft })
  const again = () => {
    if (busy || working) return
    send({ do: 'reply', text: wish })
    setWish('')
  }
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(draft)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      area.current.select()
    }
  }
  return (
    <div className="check office-mail">
      <section aria-label="E-mail message">
        <h2 translate="no">{view.title || '–'}</h2>
        <p className="note">
          <span translate="no">{view.from}</span>
          {view.date && <span translate="no">, {date(view.date.slice(0, 10))}</span>}
        </p>
        {view.points.length > 0 && (
          <ul className="office-points">
            {view.points.map((p) => (
              <li key={p} translate="no">
                {p}
              </li>
            ))}
          </ul>
        )}
        {view.asks.length > 0 && (
          <>
            <h3>What is asked of you</h3>
            {view.asks.map((a, i) => (
              <div key={i} className="talk-one">
                <p translate="no">{a.what}</p>
                {a.quote && (
                  <span className="talk-place">
                    <q translate="no">{a.quote}</q>
                  </span>
                )}
              </div>
            ))}
          </>
        )}
        {view.files.length > 0 && (
          <ul className="start-files office-files">
            {view.files.map(([name, size], i) => (
              <li key={i} className="start-file">
                <Page width={20} height={20} />
                <span className="start-name" translate="no">
                  {name}
                </span>
                <span className="chip-meta">{bytes(size)}</span>
              </li>
            ))}
          </ul>
        )}
        <details className="helper-left" open={view.points.length === 0}>
          <summary>The whole e-mail</summary>
          <p className="office-body" translate="no">
            {view.body}
          </p>
          {view.older && (
            <p className="office-body office-older" translate="no">
              {view.older}
            </p>
          )}
        </details>
      </section>
      <section aria-label="Your answer">
        <div className="field">
          <span className="label">Subject</span>
          <Line value={view.subject} busy={busy} label="Subject" onSave={(text) => send({ do: 'subject', text })} strong />
        </div>
        <textarea ref={area} className="office-draft" value={draft} maxLength={12000} disabled={working} onChange={(e) => setDraft(e.target.value)} onBlur={save} aria-label="Your answer" />
        {view.gaps.length > 0 && (
          <p className="notice" data-tone="warn">
            <Alert width={16} height={16} />
            <span>
              Only you can know this: <span translate="no">{view.gaps.join(', ')}</span>
            </span>
          </p>
        )}
        {view.strange.length > 0 && (
          <p className="notice" data-tone="warn">
            <Alert width={16} height={16} />
            <span>
              These numbers are not in the e-mail: <span translate="no">{view.strange.join(', ')}</span>
            </span>
          </p>
        )}
        <div className="row">
          <Choice name="Tone" options={TONES} value={view.tone} disabled={busy || working} onChange={(kind) => send({ do: 'reply', text: '', kind })} />
          <button type="button" className="btn ghost" onClick={copy}>
            <Copy width={16} height={16} /> {copied ? 'Copied' : 'Copy the text'}
          </button>
        </div>
        <form
          className="talk-form"
          onSubmit={(e) => {
            e.preventDefault()
            again()
          }}
        >
          <textarea value={wish} rows={2} maxLength={2000} onChange={(e) => setWish(e.target.value)} onKeyDown={onEnter(again)} placeholder="What should the answer say? For example: yes, but only after Wednesday" aria-label="What should the answer say?" />
          {working ? (
            <button type="button" className="btn ghost" onClick={() => api.stopChat(job.id).catch(() => {})}>
              Stop
            </button>
          ) : (
            <button type="submit" className="btn primary" disabled={busy}>
              Write again
            </button>
          )}
        </form>
        {working && (
          <p className="note" aria-live="polite">
            {helping.message}
          </p>
        )}
        <p className="note">Klade sends nothing. Open puts the answer into your mail program as a draft.</p>
      </section>
    </div>
  )
}
