import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { Value } from './CalcView.jsx'
import { PagePanel } from './CheckView.jsx'
import { Choice, LANGUAGES, Line, NONE, Tick } from './Helpers.jsx'
import { Alert, Bin } from './Icons.jsx'
import { Quote, mark } from './Office.jsx'

/** Four jobs with whole documents: a PDF as a Word file, the same change in many files, a long file on one page, and the minutes of a meeting. */

/** A longer text that is sent when its field is left. It is as high as its words. */
function Area({ value, onSave, ...rest }) {
  const [draft, setDraft] = useState(null)
  const box = useRef(null)
  useEffect(() => setDraft(null), [value])
  useLayoutEffect(() => {
    const el = box.current
    const fit = () => {
      el.style.height = 'auto'
      el.style.height = `${el.scrollHeight + 2}px`
    }
    fit()
    const watch = new ResizeObserver(fit)
    watch.observe(el.parentElement)
    return () => watch.disconnect()
  }, [draft, value])
  return <textarea ref={box} className="paper-area" rows={1} value={draft ?? value} onChange={(e) => setDraft(e.target.value)} onBlur={() => draft !== null && draft !== value && onSave(draft)} autoComplete="off" {...rest} />
}

const Warn = ({ children }) => (
  <p className="notice" data-tone="warn">
    <Alert width={16} height={16} />
    <span>{children}</span>
  </p>
)

/* ---- a PDF as a Word file --------------------------------------------------------------------- */
const Counts = ({ f }) => (
  <span className="paper-counts">
    <span>{f.pages === 1 ? '1 page' : `${f.pages} pages`}</span>
    {f.tables > 0 && <span>{f.tables === 1 ? '1 table' : `${f.tables} tables`}</span>}
    {f.pictures > 0 && <span>{f.pictures === 1 ? '1 picture' : `${f.pictures} pictures`}</span>}
  </span>
)

export function ToWord({ job, view, send, busy }) {
  const lost = view.files.filter((f) => !f.why && f.lost.length > 0)
  return (
    <div className="paper-word">
      <div className="paper-bar">
        <Choice
          name="Layout"
          options={[
            [false, 'Like the original'],
            [true, 'Plain, easy to change'],
          ]}
          value={view.simple}
          disabled={busy}
          onChange={(off) => send({ do: 'simple', off })}
        />
        {view.files.length === 1 && <Counts f={view.files[0]} />}
      </div>
      {view.files.length > 1 && (
        <ul className="start-files paper-files">
          {view.files.map((f, i) => (
            <li key={i} className="start-file">
              <span className="start-name" translate="no">{f.name}</span>
              {f.why ? <span className="paper-why">{f.why}</span> : <Counts f={f} />}
            </li>
          ))}
        </ul>
      )}
      {view.beside && view.files.length === 1 && view.files[0].pages > view.leaves && <p className="note">{`Only the first ${view.leaves} pages are shown. The Word file has all of them.`}</p>}
      {lost.map((f) => (
        <Warn key={f.name}>
          {view.files.length > 1 && <b translate="no">{f.name}: </b>}
          <span>Look whether these words are in the Word file: </span>
          <span translate="no">{f.lost.join(', ')}</span>
        </Warn>
      ))}
      <PagePanel
        job={job}
        found={NONE}
        now={null}
        count={view.leaves}
        onPick={() => {}}
        heads={
          view.beside && (
            <p className="paper-heads">
              <span>{view.files.length > 1 ? 'The first original' : 'The original'}</span>
              <span>The Word file</span>
            </p>
          )
        }
      />
    </div>
  )
}

/* ---- the same change in many files ------------------------------------------------------------ */
function Place({ r, send, busy }) {
  return (
    <li data-off={r.off || undefined}>
      <label className="helper-tick">
        <Tick on={!r.off} busy={busy} onChange={() => send({ do: 'off', key: r.key })} label="Change it here" />
      </label>
      <div>
        <p translate="no">
          {r.before}
          <del translate="no">{r.old}</del> {r.akin && !r.number ? null : <ins translate="no">{r.new}</ins>}
          {r.after}
        </p>
        {r.akin && !r.number && (
          <label className="paper-own">
            <span>Becomes</span>
            <Value kind="text" value={r.new} maxLength={300} translate="no" onSave={(text) => send({ do: 'text', key: r.key, text })} />
          </label>
        )}
        <small>
          <span translate="no">{r.where}</span>
          {r.more > 0 && <span>{r.more === 1 ? ' and 1 more cell' : ` and ${r.more} more cells`}</span>}
        </small>
      </div>
    </li>
  )
}

export function Swap({ view, send, busy }) {
  const id = useId()
  const sure = view.rows.filter((r) => !r.akin)
  const akin = view.rows.filter((r) => r.akin && !r.number)
  const numbers = view.rows.filter((r) => r.number)
  const list = (rows) => (
    <ul className="helper-changes">
      {rows.map((r) => (
        <Place key={r.key} r={r} send={send} busy={busy} />
      ))}
    </ul>
  )
  return (
    <div className="calc paper-swap">
      <div className="calc-side">
        <section className="calc-box">
          <h2>What changes</h2>
          {view.pairs.map((p, i) => (
            <div key={i} className="paper-pair">
              <label htmlFor={`${id}-a${i}`}>Old words</label>
              <Value id={`${id}-a${i}`} kind="text" focus={i > 0 && !p.old && i === view.pairs.length - 1} value={p.old} maxLength={300} translate="no" onSave={(text) => send({ do: 'old', n: i, text })} />
              <label htmlFor={`${id}-b${i}`}>New words</label>
              <Value id={`${id}-b${i}`} kind="text" value={p.new} maxLength={300} translate="no" onSave={(text) => send({ do: 'new', n: i, text })} />
              {view.pairs.length > 1 && (
                <button type="button" className="icon-btn" disabled={busy} onClick={() => send({ do: 'drop', n: i })} aria-label="Remove this change" title="Remove this change">
                  <Bin width={16} height={16} />
                </button>
              )}
            </div>
          ))}
          <button type="button" className="btn ghost" disabled={busy || view.pairs.some((p) => !p.old) || view.pairs.length >= 20} onClick={() => send({ do: 'add' })}>
            One more change
          </button>
          {[
            ['whole', 'Whole words only'],
            ['case', 'Only with the same capital letters'],
            ['names', 'Names of the files too'],
          ].map(([k, label]) => (
            <label key={k} className="helper-tick">
              <Tick on={view[k]} busy={busy} onChange={() => send({ do: k })} />
              <span>{label}</span>
            </label>
          ))}
        </section>
        <section className="calc-box">
          <h2>Files</h2>
          <ul className="paper-list">
            {view.files.map((f, i) => (
              <li key={i} data-none={(!f.count && !f.why) || undefined}>
                <span translate="no" title={f.name}>{f.name}</span>
                {f.why ? <small>{f.why}</small> : <small>{f.count === 1 ? '1 place' : `${f.count} places`}</small>}
              </li>
            ))}
          </ul>
        </section>
      </div>
      <div className="calc-result" aria-busy={busy || undefined}>
        {!view.ready ? (
          <p className="note">Write the old and the new words on the left. Then every place where they stand appears here.</p>
        ) : view.all === 0 ? (
          <Warn>These words are not in the files. Look whether they are written the same way there.</Warn>
        ) : null}
        {view.files.map((f, i) => {
          const rows = sure.filter((r) => r.file === i)
          return rows.length ? (
            <section key={i}>
              <h2 className="paper-file" translate="no">{f.name}</h2>
              {list(rows)}
            </section>
          ) : null
        })}
        {numbers.length > 0 && (
          <section>
            <h2>Numbers in cells</h2>
            <p className="note">Each of them can be a year or an amount. Tick the years.</p>
            {list(numbers)}
          </section>
        )}
        {akin.length > 0 && (
          <section>
            <h2>The same words with another ending</h2>
            <p className="note">They change only when you tick them. Give the new words the right ending first.</p>
            {list(akin)}
          </section>
        )}
        {view.all > view.rows.length && <p className="note">{`Only the first ${view.rows.length} places are shown. All ${view.all} are changed.`}</p>}
        {view.ready && view.files.some((f) => /\.xls[xm]$/i.test(f.name)) && <p className="note">In Excel files the names of sheets, dates and formulas stay as they are.</p>}
      </div>
    </div>
  )
}

/** The point is the sentence itself, nobody needs it twice. */
const same = (r) => r.text.replace(/[\s.]+$/, '') === r.place.quote.replace(/[\s.]+$/, '')

/* ---- a long file on one page ------------------------------------------------------------------ */
export function Digest({ job, view, send, busy }) {
  const [all, setAll] = useState(false)
  const [kept, setKept] = useState([]) // taken out a moment ago: the row stays where it is, so it can be put back
  const [at, setAt] = useState(() => (view.rows.find((r) => r.on) || view.rows[0]).n)
  const shown = view.rows.filter((r) => all || r.on || kept.includes(r.n))
  const found = view.rows.map((r) => mark(r.n, r.place))
  const now = found.find((f) => f.id === at) || null
  const working = !!view.helping && view.helping.status === 'working'
  const several = view.names.length > 1
  const head = (r) => (several ? r.place.file : r.place.heading)
  return (
    <div className="check" data-pages={view.pages || undefined}>
      <div className="check-list">
        <div className="paper-bar">
          <Choice
            name="Length"
            options={[
              ['short', 'Short'],
              ['normal', 'Normal'],
              ['long', 'Long'],
            ]}
            value={view.size}
            disabled={busy}
            onChange={(kind) => {
              setKept([])
              send({ do: 'size', kind })
            }}
          />
          <label className="paper-tongue">
            <span>Language</span>
            <select value={view.language} disabled={busy} onChange={(e) => send({ do: 'language', text: e.target.value })}>
              {[...new Set([...LANGUAGES, view.language])].map((l) => (
                <option key={l} value={l}>
                  {l}
                </option>
              ))}
            </select>
          </label>
        </div>
        {working ? (
          <p className="row" aria-live="polite">
            <span className="note">{view.helping.message}</span>
            <button type="button" className="btn ghost" onClick={() => api.stopChat(job.id).catch(() => {})}>
              Stop
            </button>
          </p>
        ) : (
          view.other && <Warn>The AI did not write in the language you chose. Choose it again, or try another model.</Warn>
        )}
        {view.cut && <Warn>This file is very long. Klade read only the first part of it.</Warn>}
        <h2 id="paper-short">In short</h2>
        <Area value={view.short} maxLength={3000} disabled={busy} aria-labelledby="paper-short" translate="no" onSave={(text) => send({ do: 'short', text })} />
        <div className="helper-tabs">
          <Choice
            name="Show"
            options={[
              [false, `In the summary: ${view.used}`],
              [true, `Everything found: ${view.rows.length}`],
            ]}
            value={all}
            onChange={setAll}
          />
        </div>
        {shown.map((r, i) => (
          <section key={r.n} className="office-topic">
            {head(r) && (i === 0 || head(shown[i - 1]) !== head(r)) && <h2 translate="no">{head(r)}</h2>}
            <article className="office-clause" data-off={!r.on || undefined} data-on={r.n === at || undefined}>
              <Tick
                on={r.on}
                busy={busy}
                onChange={() => {
                  setKept([...kept, r.n])
                  send({ do: 'off', n: r.n })
                }}
                label="Into the summary"
              />
              <div>
                <Line value={r.text} busy={busy} label="Point" onSave={(text) => send({ do: 'text', n: r.n, text })} />
                {same(r) ? (
                  <button type="button" className="link paper-page" onClick={() => setAt(r.n)}>
                    {r.place.page ? `page ${r.place.page}` : 'Word for word from the file'}
                  </button>
                ) : (
                  <Quote place={r.place} on={r.n === at} onClick={() => setAt(r.n)} several={several} />
                )}
              </div>
            </article>
          </section>
        ))}
        <p className="note">Every point has its sentence from the file. Points without one, and numbers that are not there, were left out.</p>
      </div>
      {view.pages && <PagePanel job={job} found={found.filter((f) => f.id === at)} now={now} count={view.leaves} onPick={() => {}} />}
    </div>
  )
}

/* ---- the minutes of a meeting ----------------------------------------------------------------- */
const ABOUT = [
  ['title', 'Title'],
  ['date', 'Date'],
  ['time', 'Time'],
  ['chair', 'Chair'],
  ['secretary', 'Secretary'],
  ['place', 'Place'],
  ['next', 'Next meeting'],
  ['people', 'Present'],
  ['absent', 'Absent'],
]
const HALF = ['date', 'time', 'chair', 'secretary', 'place', 'next'] // two of them side by side

export function Minutes({ job, view, send, busy }) {
  const id = useId()
  const own = (key, n, field) => ({ onSave: (text) => send({ do: 'text', kind: key, n, field, text }), translate: 'no' })
  const tick = (key, n, x) => <Tick on={!x.off} busy={busy} onChange={() => send({ do: 'off', kind: key, n })} label="Into the minutes" />
  const add = (key, label) => (
    <button type="button" className="btn ghost" disabled={busy || view[key].some((x) => !(x.text || x.what || x.name))} onClick={() => send({ do: 'add', kind: key })}>
      {label}
    </button>
  )
  return (
    <div className="check paper-minutes" data-pages={view.pages || undefined}>
      <div>
        <section className="calc-box">
          <h2>The meeting</h2>
          <div className="paper-about">
            {ABOUT.map(([k, label]) => (
              <div key={k} className="calc-part" data-half={HALF.includes(k) || undefined} data-missing={view.missing.includes(k) || undefined}>
                <label htmlFor={`${id}-${k}`}>{label}</label>
                {k === 'people' || k === 'absent' ? (
                  <Area id={`${id}-${k}`} value={view[k]} maxLength={3000} placeholder="Names with commas between them" translate="no" onSave={(text) => send({ do: 'field', field: k, text })} />
                ) : (
                  <Value id={`${id}-${k}`} kind={k === 'date' ? 'date' : 'text'} value={view[k]} maxLength={300} translate="no" onSave={(text) => send({ do: 'field', field: k, text: k === 'date' ? text.split('-').reverse().join('.') : text })} />
                )}
                {k === 'date' && !view.date && view.said && <small translate="no">{view.said}</small>}
              </div>
            ))}
          </div>
        </section>
        <section className="calc-box">
          <h2>What was discussed</h2>
          {view.topics.map((x, n) => (
            <div key={n} className="paper-item" data-off={x.off || undefined}>
              {tick('topics', n, x)}
              <div>
                <Value kind="text" className="paper-strong" value={x.name} maxLength={300} aria-label="Topic" placeholder="Topic" {...own('topics', n, 'name')} />
                <Area value={x.text} maxLength={2000} aria-label="What was said" placeholder="What was said" {...own('topics', n, 'text')} />
              </div>
            </div>
          ))}
          {add('topics', 'Add a topic')}
        </section>
        <section className="calc-box">
          <h2>Decisions</h2>
          {view.decisions.map((x, n) => (
            <div key={n} className="paper-item" data-off={x.off || undefined}>
              {tick('decisions', n, x)}
              <Area value={x.text} maxLength={2000} aria-label="Decision" placeholder="What was decided" {...own('decisions', n, 'text')} />
            </div>
          ))}
          {add('decisions', 'Add a decision')}
        </section>
        <section className="calc-box">
          <h2>Tasks</h2>
          {view.tasks.map((x, n) => (
            <div key={n} className="paper-item" data-off={x.off || undefined}>
              {tick('tasks', n, x)}
              <div>
                <Area value={x.what} maxLength={2000} aria-label="What has to be done" placeholder="What has to be done" {...own('tasks', n, 'what')} />
                <div className="paper-who">
                  <Value kind="text" value={x.who} maxLength={100} aria-label="Who" placeholder="Who" data-gap={!x.who || undefined} {...own('tasks', n, 'who')} />
                  <Value kind="text" value={x.day ? x.day.split('-').reverse().join('.') : x.due} maxLength={100} aria-label="Until when" placeholder="Until when" {...own('tasks', n, 'due')} />
                </div>
              </div>
            </div>
          ))}
          {add('tasks', 'Add a task')}
        </section>
        <details className="helper-left">
          <summary>Your notes</summary>
          <p className="office-body" translate="no">{view.notes}</p>
        </details>
        <p className="note">Names, dates and numbers that are not in your notes were left out. What is missing is yellow in the file.</p>
      </div>
      {view.pages && <PagePanel job={job} found={NONE} now={null} count={view.leaves} onPick={() => {}} />}
    </div>
  )
}
