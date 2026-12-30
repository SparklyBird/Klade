import { Fragment, useMemo, useState } from 'react'
import { Alert, Check, Page, Swap } from './Icons.jsx'
import { AskAgain, CompareChoices } from './Asked.jsx'
import { Findings, PagePanel, RunView, many } from './CheckView.jsx'
import { language } from './i18n.js'
import { OpenResult } from './Sheets.jsx'

const FEW = 120

/** commas: the reports write 1,234.50 */
const format = (v, digits = 2, commas = false) => {
  if (v == null) return ''
  const text = v.toLocaleString('en-US', { maximumFractionDigits: digits })
  if (commas) return text
  const spaced = text.replace(/,/g, '\u00a0')
  return language() === 'en' ? spaced : spaced.replace('.', ',')
}
const changeOf = (n) => (n.z ?? 0) - (n.x ?? 0)
const shareOf = (n) => (n.x ? changeOf(n) / Math.abs(n.x) : n.z ? Infinity : 0)

function Marked({ parts, side }) {
  return parts[side].map(([text, changed], i) => (changed ? <mark key={i} translate="no">{text}</mark> : <span key={i} translate="no">{text}</span>))
}

/** Two reports side by side: what does not match, all numbers, and the text. */
export default function CompareView({ job, busy, onReset, onCancel, onRetry, onSwap, onAgain }) {
  const [view, setView] = useState('')
  const [order, setOrder] = useState('report')
  const [all, setAll] = useState(false)
  const [at, setAt] = useState(0)
  const audit = job && job.status === 'done' ? job.audit : null
  const commas = useMemo(() => !!audit && audit.numbers.some((n) => /^\D*\d{1,3}(,\d{3})+(\.\d+)?\D*$/.test(n.b || n.a || '')), [audit])
  const numbers = useMemo(() => {
    if (!audit) return []
    return order === 'report' ? audit.numbers : [...audit.numbers].sort((a, b) => Math.abs(changeOf(b)) - Math.abs(changeOf(a)))
  }, [audit, order])
  if (!audit) return <RunView job={job} running="Comparing" failure="The files could not be compared" onReset={onReset} onCancel={onCancel} onRetry={onRetry} />

  const { findings, texts, names, years, counts, asked } = audit
  const [manyNumbers, manyTexts] = audit.all
  const twoYears = years.length === 2
  const same = !findings.length && !manyNumbers && !manyTexts
  const tabs = [
    twoYears && ['look', 'To look at', findings.length],
    asked.numbers && ['numbers', twoYears ? 'Year over year' : 'Numbers that changed', manyNumbers],
    asked.texts && ['text', 'Text that changed', manyTexts],
  ].filter(Boolean)
  const best = twoYears && findings.length ? 'look' : asked.numbers && (manyNumbers || !manyTexts) ? 'numbers' : 'text'
  const open = tabs.some(([id]) => id === view) ? view : tabs.some(([id]) => id === best) ? best : tabs[0][0]
  const wrong = findings.filter((f) => f.level === 'wrong').length
  const summary = twoYears
    ? wrong
      ? `${many(wrong, 'amount', 'amounts')} of ${years[0]} ${wrong === 1 ? 'differs' : 'differ'} from last year’s report`
      : asked.numbers
        ? `The amounts of ${years[0]} are the same in both reports`
        : manyTexts
          ? `${many(manyTexts, 'sentence', 'sentences')} changed`
          : 'No differences'
    : same
      ? 'No differences'
      : [manyNumbers && many(manyNumbers, 'number', 'numbers'), manyTexts && many(manyTexts, 'sentence', 'sentences')].filter(Boolean).join(' and ') + ' changed'
  const heads = twoYears ? years : ['Before', 'After']
  const shown = all ? numbers : numbers.slice(0, FEW)
  return (
    <>
      <div className="slim check-top">
        <section className="slim-part compare-names" data-role="source" aria-label="Files">
          <Page width={18} height={18} />
          <span className="compare-two">
            {names.map((n, i) => (
              <span key={i} className="slim-name" title={n}>
                <small>{heads[i]}</small> <span translate="no">{n}</span>
              </span>
            ))}
          </span>
          {!twoYears && (
            <button type="button" className="icon-btn" disabled={busy} onClick={onSwap} aria-label="Swap the files" title="The other one is the older file">
              <Swap width={16} height={16} />
            </button>
          )}
          <button type="button" className="link" onClick={onReset}>
            Start over
          </button>
        </section>
        <section className="slim-part slim-style check-sum" data-role={wrong ? 'warn' : 'result'} aria-label="Result">
          {wrong ? <Alert width={18} height={18} /> : <Check width={18} height={18} />}
          <b>{summary}</b>
        </section>
        <section className="slim-part slim-result" data-role="result" aria-label="File">
          <OpenResult key={`${job.id}-${job.version}`} job={job} short />
        </section>
      </div>
      <p className="note check-file">
        The file is an Excel workbook with everything below. Compared: {[asked.numbers && many(counts.tables || 0, 'table', 'tables'), asked.numbers && many(counts.numbers || 0, 'number', 'numbers'), asked.texts && many(counts.sentences || 0, 'sentence', 'sentences')].filter(Boolean).join(', ')}.
        {counts.new ? ` ${many(counts.new, 'table is', 'tables are')} only in the second file.` : ''}
        {counts.gone ? ` ${many(counts.gone, 'table is', 'tables are')} only in the first file.` : ''}
        {counts.slight ? ` ${many(counts.slight, 'small difference is', 'small differences are')} left out.` : ''}
        {counts.digits ? ` ${many(counts.digits, 'sentence with only another number is', 'sentences with only another number are')} left out.` : ''}
      </p>
      <AskAgain key={JSON.stringify(asked)} name="Compare something else" start="Compare again" value={asked} busy={busy} onAgain={onAgain}>
        {(now, set) => <CompareChoices value={now} onChange={set} />}
      </AskAgain>
      {job.warnings.length > 0 && (
        <div className="notice" data-tone="warn">
          <Alert width={16} height={16} />
          <span>{job.warnings.join(' ')}</span>
        </div>
      )}
      <div className="compare-tabs">
        <div className="seg" role="radiogroup" aria-label="Show">
          {tabs.map(([id, name, n]) => (
            <label key={id}>
              <input type="radio" name="compare-view" checked={open === id} onChange={() => setView(id)} />
              <span>
                {name} <i>{n}</i>
              </span>
            </label>
          ))}
        </div>
        {open === 'numbers' && numbers.length > 1 && (
          <label className="compare-order">
            Order
            <select value={order} onChange={(e) => setOrder(e.target.value)}>
              <option value="report">As in the report</option>
              <option value="big">Biggest change first</option>
            </select>
          </label>
        )}
      </div>

      {open === 'look' && (
        <div className="check" data-pages={job.slides > 0 || job.preview === 'working' || undefined}>
          <div className="check-list">
            {findings.length === 0 && <p className="check-none">Nothing found. Every amount of last year that stands in both reports is the same.</p>}
            <Findings found={findings} at={at} onPick={setAt} />
          </div>
          <PagePanel job={job} found={findings} now={findings[at]} onPick={setAt} />
        </div>
      )}

      {open === 'numbers' &&
        (numbers.length === 0 ? (
          <p className="check-none">{counts.slight ? 'Apart from small differences, all numbers in tables are the same.' : 'All numbers in tables are the same.'}</p>
        ) : (
          <div className="compare-table">
            <table>
              <thead>
                <tr>
                  <th>Row</th>
                  {!twoYears && <th>Column</th>}
                  <th className="num">{heads[0]}</th>
                  <th className="num">{heads[1]}</th>
                  <th className="num">Difference</th>
                  <th className="num">%</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((n, i) => {
                  const share = shareOf(n)
                  return (
                    <Fragment key={i}>
                      {order === 'report' && n.table !== shown[i - 1]?.table && (
                        <tr className="group">
                          <th colSpan={twoYears ? 5 : 6} translate="no">
                            {n.table}
                          </th>
                        </tr>
                      )}
                      <tr>
                        <td translate="no">
                          {n.row}
                          {order !== 'report' && <small translate="no">{n.table}</small>}
                        </td>
                        {!twoYears && <td translate="no">{n.column}</td>}
                        <td className="num">{n.a || '–'}</td>
                        <td className="num">{n.b || '–'}</td>
                        <td className="num" data-sign={changeOf(n) < 0 ? 'less' : changeOf(n) > 0 ? 'more' : undefined}>
                          {changeOf(n) > 0 ? '+' : ''}
                          {format(changeOf(n), 2, commas)}
                        </td>
                        <td className="num">{share === Infinity ? 'new' : `${share > 0 ? '+' : ''}${format(share * 100, 1)}`}</td>
                      </tr>
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
            {shown.length < numbers.length && (
              <button type="button" className="btn ghost" onClick={() => setAll(true)}>
                Show all {numbers.length}
              </button>
            )}
            {audit.all[0] > audit.numbers.length && <p className="note">The other {audit.all[0] - audit.numbers.length} are in the workbook.</p>}
          </div>
        ))}

      {open === 'text' &&
        (texts.length === 0 ? (
          <p className="check-none">{twoYears ? 'Apart from the years, the text is the same.' : 'The text is the same.'}</p>
        ) : (
          <ol className="compare-text">
            {texts.map((t, i) => (
              <li key={i} data-kind={t.kind}>
                {t.place && <small translate="no">{t.place}</small>}
                <p translate="no">{t.kind === 'changed' ? <Marked parts={t.parts} side={0} /> : t.a || <i>Not there</i>}</p>
                <p translate="no">{t.kind === 'changed' ? <Marked parts={t.parts} side={1} /> : t.b || <i>Taken out</i>}</p>
              </li>
            ))}
          </ol>
        ))}
    </>
  )
}
