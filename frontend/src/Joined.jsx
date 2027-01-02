import { useId, useState } from 'react'
import { Line, Tick } from './Helpers.jsx'
import { Alert, ChevronDown } from './Icons.jsx'
import { Workbook } from './SheetPreview.jsx'

/** Many tables that became one: which files, which columns, and what is added up. */
export default function Joined({ job, view, send, busy }) {
  const id = useId()
  const [open, setOpen] = useState(null) // the column whose places are shown
  const on = view.tables.map((t, i) => [t, i]).filter(([t]) => !t.off)
  const name = (t) => (t.sheet ? `${t.file}, ${t.sheet}` : t.file)
  const pick = (what, label, none) => (
    <div className="calc-part">
      <label htmlFor={`${id}-${what}`}>{label}</label>
      <select id={`${id}-${what}`} value={view[what] ?? -1} disabled={busy} onChange={(e) => send({ do: what, column: Number(e.target.value) })}>
        <option value={-1}>{none}</option>
        {view.columns.map((c, i) => c.off || (
          <option key={i} value={i} translate="no">{c.name}</option>
        ))}
      </select>
    </div>
  )
  return (
    <div className="calc">
      <div className="calc-side">
        <section className="calc-box">
          <h2>Files</h2>
          <ul className="join-files">
            {view.tables.map((t, i) => (
              <li key={i}>
                <label className="ledger-tick">
                  <Tick on={!t.off} busy={busy} onChange={() => send({ do: 'switch', n: i })} />
                  <span translate="no">{name(t)}</span>
                  <small>{t.rows === 1 ? '1 row' : `${t.rows} rows`}</small>
                </label>
              </li>
            ))}
          </ul>
        </section>
        <section className="calc-box">
          <h2>The new table</h2>
          <label className="ledger-tick">
            <Tick on={view.source} busy={busy} onChange={() => send({ do: 'source' })} />
            <span>A column with the name of the file</span>
          </label>
          {(view.twice > 0 || view.once) && (
            <label className="ledger-tick">
              <Tick on={view.once} busy={busy} onChange={() => send({ do: 'once' })} />
              <span>{view.twice === 1 ? '1 row stands there twice, take it once' : `${view.twice} rows stand there twice, take them once`}</span>
            </label>
          )}
          {pick('by', 'Sums by', 'No extra sheet')}
          {pick('order', 'Sort by', 'As the files stand')}
        </section>
        <section className="calc-box">
          <h2>Columns</h2>
          <p className="note">Click a name to change it. The arrow shows where a column comes from.</p>
          <ul className="join-columns">
            {view.columns.map((c, i) => (
              <li key={i} data-off={c.off || undefined}>
                <div>
                  <Tick on={!c.off} busy={busy} label={c.name} own onChange={() => send({ do: 'column', n: i })} />
                  <Line value={c.name} busy={busy} label="Name of the column" onSave={(text) => send({ do: 'name', n: i, text })} />
                  {c.in < view.on && <small data-few>{`in ${c.in} of ${view.on}`}</small>}
                  <button type="button" className="icon-btn" aria-expanded={open === i} aria-label={`Where it comes from: ${c.name}`} title="Where it comes from" onClick={() => setOpen(open === i ? null : i)}>
                    <ChevronDown width={16} height={16} />
                  </button>
                </div>
                {open === i && (
                  <div className="join-from">
                    {on.map(([t, k]) => (
                      <div key={k} className="calc-part">
                        <label htmlFor={`${id}-${i}-${k}`} translate="no">{name(t)}</label>
                        <select id={`${id}-${i}-${k}`} value={c.at[k]} disabled={busy} onChange={(e) => send({ do: 'place', n: i, row: k, column: Number(e.target.value) })}>
                          <option value={-1}>Not there</option>
                          {t.heads.map((h, x) => (
                            <option key={x} value={x} translate="no">{h || x + 1}</option>
                          ))}
                        </select>
                      </div>
                    ))}
                    {view.columns.length > 1 && (
                      <div className="calc-part">
                        <label htmlFor={`${id}-${i}-into`}>Put it together with</label>
                        <select id={`${id}-${i}-into`} value={-1} disabled={busy} onChange={(e) => (send({ do: 'into', n: i, column: Number(e.target.value) }), setOpen(null))}>
                          <option value={-1}>Choose a column</option>
                          {view.columns.map((x, k) => k === i || (
                            <option key={k} value={k} translate="no">{x.name}</option>
                          ))}
                        </select>
                      </div>
                    )}
                    <div className="row">
                      <button type="button" className="link" disabled={busy || i === 0} onClick={() => (send({ do: 'move', n: i, column: i - 1 }), setOpen(i - 1))}>
                        Further left
                      </button>
                      <button type="button" className="link" disabled={busy || i === view.columns.length - 1} onClick={() => (send({ do: 'move', n: i, column: i + 1 }), setOpen(i + 1))}>
                        Further right
                      </button>
                    </div>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </section>
      </div>
      <div className="calc-result" aria-busy={busy || undefined}>
        {view.count === 0 && (
          <p className="notice" data-tone="warn">
            <Alert width={16} height={16} />
            <span>There are no rows in these tables.</span>
          </p>
        )}
        <Workbook job={job} />
      </div>
    </div>
  )
}
