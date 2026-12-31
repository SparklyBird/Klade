import { useEffect, useId, useRef, useState } from 'react'
import { Value, typed } from './CalcView.jsx'
import { Alert, Bin, ChevronLeft, ChevronRight, Undo } from './Icons.jsx'
import { locale, translated } from './i18n.js'

const WHY = [
  ['vacation', 'Vacation'],
  ['sick', 'Sick leave'],
  ['trip', 'Business trip'],
  ['unpaid', 'Unpaid leave'],
  ['away', 'Other absence'],
]
const next = (month, by) => {
  const [y, m] = month.split('-').map(Number)
  const d = new Date(Date.UTC(y, m - 1 + by, 1))
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, '0')}`
}
const monthName = (month) => {
  const [y, m] = month.split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString(locale() || 'en', { month: 'long', year: 'numeric', timeZone: 'UTC' })
}

/** The table: a row for each employee, a column for each day. One cell at a time is a field, the arrows go to the next one. */
function Grid({ view, send }) {
  const [at, setAt] = useState(null) // [person, day]
  const [draft, setDraft] = useState(null)
  const box = useRef(null)
  const field = useRef(null)
  const last = view.days.length
  useEffect(() => {
    if (at && field.current) {
      field.current.focus()
      field.current.select()
    }
  }, [at && at.join()])
  const save = () => {
    if (at && draft !== null && draft.trim() !== view.people[at[0]].cells[at[1]].v) send({ do: 'cell', n: at[0], row: at[1] + 1, text: draft })
    setDraft(null)
  }
  const go = (n, d) => {
    save()
    setAt(n >= 0 && n < view.people.length && d >= 0 && d < last ? [n, d] : at)
  }
  const key = (e) => {
    const [n, d] = at
    const step = { Enter: [1, 0], ArrowDown: [1, 0], ArrowUp: [-1, 0], Tab: [0, e.shiftKey ? -1 : 1], ...(draft === null && { ArrowRight: [0, 1], ArrowLeft: [0, -1] }) }[e.key]
    if (e.key === 'Escape') {
      setDraft(null)
      setAt(null)
    } else if (step && !(e.key === 'Tab' && (d + step[1] < 0 || d + step[1] >= last))) {
      e.preventDefault()
      go(n + step[0], d + step[1])
    }
  }
  return (
    <div className="hours-grid" ref={box}>
      <table>
        <thead>
          <tr>
            <th>Employee</th>
            <th title="Usual hours a day. 4 is half time.">Hours a day</th>
            {view.days.map((x) => (
              <th key={x.d} data-kind={x.kind} data-moved={x.moved || undefined}>
                <button type="button" onClick={() => send({ do: 'moved', n: x.d })} title={x.kind === 'holiday' ? 'Public holiday. A click makes it a working day.' : x.kind === 'rest' ? 'Day off. A click makes it a working day.' : x.kind === 'short' ? 'An hour shorter, because the next day is a public holiday. A click makes it a day off.' : 'Working day. A click makes it a day off.'}>
                  <b translate="no">{x.d}</b>
                  <small translate="no">{x.week}</small>
                </button>
              </th>
            ))}
            <th data-sum>Hours</th>
            <th data-sum>Planned</th>
            <th data-sum>Overtime</th>
            <th data-sum title="Hours between 22:00 and 6:00. Klade cannot know them, so type them in.">Night</th>
            <th data-sum title="Hours worked on weekends and public holidays">Days off</th>
            <th data-sum>Away</th>
            <th aria-label="Take out" />
          </tr>
        </thead>
        <tbody>
          {view.people.map((p, n) => (
            <tr key={n}>
              <th scope="row">
                <Value kind="text" value={p.name} maxLength={80} translate="no" aria-label="Name" onSave={(text) => send({ do: 'set', n, field: 'name', text })} />
              </th>
              <td className="hours-each">
                <Value value={typed(p.day)} translate="no" aria-label={`Hours a day, ${p.name}`} onSave={(text) => send({ do: 'set', n, field: 'day', text })} />
              </td>
              {p.cells.map((c, d) => (
                <td key={d} data-kind={view.days[d].kind} data-code={c.code || undefined} data-own={c.own || undefined}>
                  {at && at[0] === n && at[1] === d ? (
                    <input ref={field} value={draft ?? c.v} maxLength={5} translate="no" autoComplete="off" aria-label={`${p.name}, ${view.days[d].d}`} onChange={(e) => setDraft(e.target.value)} onKeyDown={key} onBlur={() => (save(), setAt((a) => (a && a[0] === n && a[1] === d ? null : a)))} />
                  ) : (
                    <button type="button" translate="no" aria-label={`${p.name}, ${view.days[d].d}: ${c.v || '–'}`} onMouseDown={(e) => (e.preventDefault(), go(n, d))} onFocus={() => at || setAt([n, d])}>
                      {c.v}
                    </button>
                  )}
                </td>
              ))}
              <td data-sum translate="no">
                <b>{typed(p.hours)}</b>
              </td>
              <td data-sum translate="no">{typed(p.norm)}</td>
              <td data-sum translate="no">{p.overtime ? typed(p.overtime) : ''}</td>
              <td data-sum className="hours-night">
                <Value value={p.night ? typed(p.night) : ''} translate="no" aria-label={`Night hours, ${p.name}`} onSave={(text) => send({ do: 'set', n, field: 'night', text: text.trim() || '0' })} />
              </td>
              <td data-sum translate="no">{p.holiday + p.rest ? typed(p.holiday + p.rest) : ''}</td>
              <td data-sum translate="no">
                {WHY.filter(([k]) => p[k][0])
                  .map(([k]) => `${view.codes[k]}\u00a0${p[k][0]}`)
                  .join(' ')}
              </td>
              <td className="hours-tools">
                {p.cells.some((c) => c.own) && (
                  <button type="button" className="icon-btn" onClick={() => send({ do: 'clear', n })} aria-label={`Worked as planned: ${p.name}`} title="Everything as planned again">
                    <Undo width={15} height={15} />
                  </button>
                )}
                <button type="button" className="icon-btn" onClick={() => send({ do: 'drop', n })} aria-label={`Take out ${p.name}`} title="Take out">
                  <Bin width={15} height={15} />
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** The timesheet of a month. Everybody has worked as planned until somebody says something else. */
export default function Hours({ view, send, busy }) {
  const id = useId()
  const [names, setNames] = useState('')
  const [notes, setNotes] = useState('')
  const [who, setWho] = useState('')
  const [why, setWhy] = useState('vacation')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const some = view.people.length > 0
  const first = `${view.month}-01`
  const end = `${view.month}-${String(view.days.length).padStart(2, '0')}`
  useEffect(() => {
    setFrom('')
    setTo('')
  }, [view.month])
  const add = () => {
    if (!names.trim()) return
    send({ do: 'add', text: names })
    setNames('')
  }
  const adder = (
    <section className="calc-box">
      <h2>
        <label htmlFor={`${id}-names`}>{some ? 'Add employees' : 'Who works for you?'}</label>
      </h2>
      <textarea id={`${id}-names`} rows={some ? 3 : 6} value={names} onChange={(e) => setNames(e.target.value)} placeholder="One name on each line. A column copied from Excel works too." autoFocus={!some} />
      <button type="button" className="btn ghost" disabled={busy || !names.trim()} onClick={add}>
        Add
      </button>
      {!some && <p className="note">Klade remembers the names on this computer. Next month you start with them.</p>}
    </section>
  )
  return (
    <div className="hours">
      <div className="hours-top">
        <div className="hours-month" role="group" aria-label="Month">
          <button type="button" className="icon-btn" disabled={busy} onClick={() => send({ do: 'month', text: next(view.month, -1) })} aria-label="Previous month" title="Previous month">
            <ChevronLeft />
          </button>
          <b translate="no">{monthName(view.month)}</b>
          <button type="button" className="icon-btn" disabled={busy} onClick={() => send({ do: 'month', text: next(view.month, 1) })} aria-label="Next month" title="Next month">
            <ChevronRight />
          </button>
        </div>
        <span>{`${view.workdays} working days, ${typed(view.norm)} hours`}</span>
        <label className="hours-firm">
          <span>Company</span>
          <Value kind="text" value={view.firm.name} maxLength={70} translate="no" onSave={(text) => send({ do: 'firm', field: 'name', text })} />
        </label>
        <label className="hours-firm">
          <span>Reg. no.</span>
          <Value kind="text" value={view.firm.reg} maxLength={30} translate="no" onSave={(text) => send({ do: 'firm', field: 'reg', text })} />
        </label>
      </div>
      {some ? (
        <>
          <Grid view={view} send={send} />
          <p className="note hours-keys">
            <span>Type hours or a letter into a day:</span>
            {WHY.map(([k, name]) => (
              <span key={k}>
                <b translate="no">{view.codes[k]}</b> {name}
              </span>
            ))}
            <span>An empty day is as planned.</span>
          </p>
          <div className="hours-more">
            <form
              className="calc-box"
              onSubmit={(e) => {
                e.preventDefault()
                if (from) send({ do: 'away', ...(who !== '' && { n: Number(who) }), kind: why, field: from, text: to || from })
              }}
            >
              <h2>Somebody was away</h2>
              <div className="hours-two">
                <div className="calc-part">
                  <label htmlFor={`${id}-who`}>Employee</label>
                  <select id={`${id}-who`} value={who} onChange={(e) => setWho(e.target.value)}>
                    <option value="">Everybody</option>
                    {view.people.map((p, n) => (
                      <option key={n} value={n} translate="no">{p.name}</option>
                    ))}
                  </select>
                </div>
                <div className="calc-part">
                  <label htmlFor={`${id}-why`}>Reason</label>
                  <select id={`${id}-why`} value={why} onChange={(e) => setWhy(e.target.value)}>
                    {WHY.map(([k, name]) => (
                      <option key={k} value={k}>{name}</option>
                    ))}
                    <option value="plan">Worked as planned</option>
                  </select>
                </div>
                <div className="calc-part">
                  <label htmlFor={`${id}-from`}>First day</label>
                  <input id={`${id}-from`} type="date" min={first} max={end} value={from} onChange={(e) => setFrom(e.target.value)} />
                </div>
                <div className="calc-part">
                  <label htmlFor={`${id}-to`}>Last day</label>
                  <input id={`${id}-to`} type="date" min={from || first} max={end} value={to} onChange={(e) => setTo(e.target.value)} />
                </div>
              </div>
              <button type="submit" className="btn ghost" disabled={busy || !from}>
                Enter
              </button>
            </form>
            <section className="calc-box">
              <h2>
                <label htmlFor={`${id}-notes`}>Or write it down</label>
              </h2>
              <textarea id={`${id}-notes`} rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder={['Anna on vacation 12.-16.01.', 'Peter worked 10 hours on 15.01.'].map(translated).join('\n')} translate="no" />
              <button
                type="button"
                className="btn ghost"
                disabled={busy || !notes.trim()}
                onClick={() => {
                  send({ do: 'notes', text: notes })
                  setNotes('')
                }}
              >
                Enter
              </button>
              {view.left.length > 0 && (
                <div className="notice" data-tone="warn">
                  <Alert width={16} height={16} />
                  <div>
                    <span>Klade did not understand this. A line needs a name, a day, and hours or a reason.</span>
                    <ul>
                      {view.left.map((x, i) => (
                        <li key={i} translate="no">{x}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}
            </section>
            {adder}
          </div>
        </>
      ) : (
        <div className="hours-first">{adder}</div>
      )}
    </div>
  )
}
