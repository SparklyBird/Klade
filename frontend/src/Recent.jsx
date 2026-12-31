import { useEffect, useState } from 'react'
import { api } from './api.js'
import { locale } from './i18n.js'
import { Close } from './Icons.jsx'
import { ART } from './Start.jsx'

const day = (time) => {
  const then = new Date(time * 1000)
  const days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(then).setHours(0, 0, 0, 0)) / 86400000)
  if (days === 0) return `Today, ${then.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })}`
  if (days === 1) return 'Yesterday'
  return then.toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: then.getFullYear() === new Date().getFullYear() ? undefined : 'numeric' })
}

const KINDS = { slides: 'Slides', xlsx: 'Excel', pdf: 'PDF', check: 'Checks', compare: 'Comparisons', ask: 'Questions', invoices: 'Invoices', bank: 'Bank statements', letters: 'Letters', proof: 'Texts', write: 'New files', paid: 'Paid or not', dates: 'Dates', hide: 'Hidden data', back: 'Names back', next: 'Next year', pages: 'PDF pages', match: 'Two lists', calc: 'Calculations', pay: 'Payment files', slips: 'Payslips', balance: 'Reconciliation statements', partners: 'Partners', bill: 'My invoices', receipts: 'Receipts', accounts: 'Accounts', explain: 'Explained numbers', contract: 'Contracts', form: 'Forms', names: 'Named files', mail: 'E-mails', word: 'Word files', digest: 'Summaries', minutes: 'Meeting minutes', swap: 'Changes in many files', hours: 'Timesheets', join: 'Joined tables', stamp: 'Stamped files', find: 'Searches' }
const PICTURES = { slides: 'summarize', xlsx: 'excel', pdf: 'pdf', check: 'check', compare: 'compare' }
const SMALL = { ask: 'Questions', invoices: 'Invoices', bank: 'Bank statement', letters: 'Letters', proof: 'Corrected or translated', write: 'New file', paid: 'Paid or not', dates: 'Dates and deadlines', hide: 'Private data hidden', back: 'Names back', next: 'Next year’s report', pages: 'PDF pages', match: 'Two lists compared', calc: 'Calculation', pay: 'Payment file', slips: 'Payslips', balance: 'Reconciliation statement', partners: 'Partners checked', bill: 'Own invoice', receipts: 'Receipts', accounts: 'Accounts', explain: 'Numbers explained', contract: 'Contract in plain words', form: 'Form filled in', names: 'Files with new names', mail: 'Answer to an e-mail', word: 'PDF as a Word file', digest: 'Summary', minutes: 'Meeting minutes', swap: 'Changed in many files', hours: 'Timesheet', join: 'Joined tables', stamp: 'Stamped or signed', find: 'Found in files' }
const LAST = { check: 'Last checks', compare: 'Last comparisons' }
const FEW = 12

function about(r) {
  if (r.mode === 'slides') return r.slides === 1 ? '1 slide' : `${r.slides} slides`
  if (r.mode === 'xlsx') return 'Excel'
  if (r.mode === 'pdf') return 'PDF'
  if (SMALL[r.mode]) return SMALL[r.mode]
  const [wrong, look] = r.found || [0, 0]
  if (r.mode === 'compare') return wrong + look === 0 ? 'No differences' : wrong + look === 1 ? '1 difference' : `${wrong + look} differences`
  if (wrong) return wrong === 1 ? '1 mistake' : `${wrong} mistakes`
  return look ? `${look} to look at` : 'Nothing found'
}

/** The last files. They can be opened and changed further, also after a restart. only: those of one job */
export default function Recent({ only, onOpen, inert }) {
  const [list, setList] = useState([])
  const [kind, setKind] = useState('')
  const [all, setAll] = useState(false)
  const [sure, setSure] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    let live = true
    api
      .recent()
      .then((r) => live && setList(only ? r.filter((x) => x.mode === only) : r))
      .catch(() => {})
    return () => {
      live = false
    }
  }, [])
  if (list.length === 0) return null
  const kinds = Object.keys(KINDS).filter((k) => list.some((r) => r.mode === k))
  const some = list.filter((r) => !kind || r.mode === kind)
  const shown = all ? some : some.slice(0, only ? 6 : FEW)
  return (
    <section className="recent" aria-label="Last files" inert={inert}>
      <div className="recent-head">
        <h2>{only ? LAST[only] || 'Done before' : 'Last files'}</h2>
        {kinds.length > 1 && (
          <div className="seg seg-sm" role="radiogroup" aria-label="Show">
            {['', ...kinds].map((k) => (
              <label key={k}>
                <input type="radio" name="recent-kind" checked={kind === k} onChange={() => setKind(k)} />
                <span>{k ? KINDS[k] : 'All'}</span>
              </label>
            ))}
          </div>
        )}
        {!only && (
          <button
            type="button"
            className="link"
            onBlur={() => setSure(false)}
            onClick={() => {
              if (!sure) return setSure(true)
              setList([])
              return api.forgetAll().catch((e) => setError(e.message))
            }}
          >
            {sure ? 'Really remove all?' : 'Remove all'}
          </button>
        )}
      </div>
      {error && (
        <p className="field-err" role="alert">
          {error}
        </p>
      )}
      <ul>
        {shown.map((r) => (
          <li key={r.id}>
            <button type="button" className="recent-open" data-mode={r.mode} onClick={() => onOpen(r.id).catch((e) => setError(e.message))}>
              {r.cover ? (
                <img src={api.coverUrl(r.id, r.time)} alt="" loading="lazy" />
              ) : (
                <span className="recent-blank">
                  <svg viewBox="0 0 64 40" aria-hidden="true">
                    {ART[PICTURES[r.mode] || r.mode]}
                  </svg>
                </span>
              )}
              <span className="recent-title" translate="no">{r.title}</span>
              <span className="recent-day">
                {about(r)}, {day(r.time)}
              </span>
            </button>
            <button
              type="button"
              className="icon-btn"
              aria-label={`Remove ${r.title} from this list`}
              title="Remove from this list. Files you saved stay."
              onClick={() => {
                setList((now) => now.filter((x) => x.id !== r.id))
                api.forget(r.id).catch((e) => setError(e.message))
              }}
            >
              <Close width={14} height={14} />
            </button>
          </li>
        ))}
      </ul>
      {shown.length < some.length && (
        <button type="button" className="btn ghost" onClick={() => setAll(true)}>
          Show all {some.length}
        </button>
      )}
    </section>
  )
}
