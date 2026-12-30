import { useEffect, useId, useState } from 'react'
import { Part, Rates, Value } from './CalcView.jsx'
import { PagePanel } from './CheckView.jsx'
import { Choice, NONE, Tick, amount, date } from './Helpers.jsx'
import { Alert, Bin, Check, Pointer } from './Icons.jsx'
import { Workbook } from './SheetPreview.jsx'

/** Four jobs of the bookkeeping: payments for the bank, payslips, reconciliation statements, and partners in the public registers. */
const LANGS = [
  ['lv', 'Latviešu'],
  ['en', 'English'],
  ['ru', 'Русский'],
]
const FIRM = { name: 'Name of the company', reg: 'Reg. no.', street: 'Street', city: 'City', iban: 'Account (IBAN)', bic: 'BIC of the bank' }
const four = (iban) => iban.replace(/(.{4})(?=.)/g, '$1 ')

/** The own company. It is remembered on this computer. No field is locked while Klade writes: people go from one to the next with Tab, and what they
    type is sent in its order. */
function Firm({ firm, fields, act, wrong = NONE, send, busy, title }) {
  const id = useId()
  return (
    <section className="calc-box">
      <h2>{title}</h2>
      {fields.map((k) => (
        <div key={k} className="calc-part" data-missing={wrong.includes(k) || undefined}>
          <label htmlFor={`${id}-${k}`}>{FIRM[k]}</label>
          <Value id={`${id}-${k}`} kind="text" value={k === 'iban' ? four(firm[k]) : firm[k]} maxLength={70} translate="no" onSave={(text) => send({ do: act, field: k, text })} />
          {k === 'iban' && firm.bank && <small translate="no">{firm.bank}</small>}
        </div>
      ))}
    </section>
  )
}

/** Which column of the table is what */
function Columns({ names, heads, cols, wanted = NONE, send, busy, title, children }) {
  const id = useId()
  return (
    <section className="calc-box">
      <h2>{title}</h2>
      {names.map(([k, label]) => (
        <div key={k} className="calc-part" data-missing={wanted.includes(k) || undefined}>
          <label htmlFor={`${id}-${k}`}>{label}</label>
          <select id={`${id}-${k}`} value={cols[k] ?? -1} disabled={busy} onChange={(e) => send({ do: 'column', field: k, column: Number(e.target.value) })}>
            <option value={-1}>{wanted.includes(k) ? 'Choose a column' : 'Not there'}</option>
            {heads.map((h, i) => (
              <option key={i} value={i} translate="no">{h}</option>
            ))}
          </select>
        </div>
      ))}
      {children}
    </section>
  )
}

const Sums = ({ items }) => (
  <dl className="calc-sums">
    {items.map(([name, v]) => (
      <div key={name}>
        <dt>{name}</dt>
        <dd translate="no">{v}</dd>
      </div>
    ))}
  </dl>
)

const Say = ({ tone = 'warn', children }) => (
  <p className="notice" data-tone={tone}>
    {tone === 'warn' ? <Pointer width={16} height={16} /> : <Check width={16} height={16} />}
    <span>{children}</span>
  </p>
)

/* ---- the payment file ------------------------------------------------------------------------- */
const WHY = {
  no_iban: 'No account number',
  typo: 'The account number has a typing mistake',
  country: 'This country does not take part in SEPA',
  no_amount: 'No amount',
  zero: 'The amount is not above zero',
  no_name: 'No name of the receiver',
  no_text: 'No details of the payment',
  bic: 'The BIC of the bank is not right',
  rounded: 'Rounded to whole cents',
  self: 'This is your own account',
  twice: 'The same payment stands here twice',
  shared: 'Several people have this account',
  bare: 'The details do not say what is paid',
}

export function Pay({ job, view, send, busy }) {
  const id = useId()
  const [tab, setTab] = useState('all')
  const stopped = view.rows.filter((r) => !r.off && r.why.length)
  const look = view.rows.filter((r) => !r.off && !r.why.length && r.note.length)
  const shown = tab === 'stopped' ? stopped : tab === 'look' ? look : view.rows
  const edit = (r, field, text) => send({ do: 'edit', row: r.row, field, text })
  useEffect(() => {
    if ((tab === 'stopped' && !stopped.length) || (tab === 'look' && !look.length)) setTab('all')
  }, [stopped.length, look.length])
  return (
    <div className="calc">
      <div className="calc-side">
        <Firm title="Who pays" firm={view.payer} fields={['name', 'iban', 'bic', 'city']} act="payer" wrong={view.wrong} send={send} busy={busy} />
        <section className="calc-box">
          <h2>Payment</h2>
          <Choice name="What is paid" options={[['salary', 'Salaries'], ['bills', 'Bills']]} value={view.kind} disabled={busy} onChange={(text) => send({ do: 'kind', text })} />
          <div className="calc-part" data-missing={view.wrong.includes('day') || undefined}>
            <label htmlFor={`${id}-day`}>Day of the payment</label>
            <Value id={`${id}-day`} kind="date" value={view.day} onSave={(text) => send({ do: 'day', text })} />
          </div>
          <div className="calc-part">
            <label htmlFor={`${id}-text`}>Details, when the table has none</label>
            <Value id={`${id}-text`} kind="text" value={view.text} maxLength={140} translate="no" onSave={(text) => send({ do: 'words', text })} />
            {view.text.includes('{nr}') && <small>The number of the invoice comes in place of the braces.</small>}
          </div>
          <label className="ledger-tick">
            <Tick on={view.one} busy={busy} onChange={() => send({ do: 'one', off: view.one })} />
            <span>One amount on the bank statement</span>
          </label>
          <label className="ledger-tick" title="For banks that still ask for pain.001.001.03">
            <Tick on={view.old} busy={busy} onChange={() => send({ do: 'old', off: view.old })} />
            <span>Older file format</span>
          </label>
        </section>
        <Columns
          title="Columns"
          names={[['name', 'Receiver'], ['iban', 'Account'], ['amount', 'Amount'], ['text', 'Details'], ['number', 'Number of the invoice'], ['bic', 'BIC']]}
          heads={view.heads}
          cols={view.cols}
          wanted={view.lacking}
          send={send}
          busy={busy}
        >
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
        </Columns>
      </div>
      <div className="calc-result" aria-busy={busy || undefined}>
        {view.lacking.length > 0 ? (
          <Say>Choose the columns with the account and the amount.</Say>
        ) : view.wrong.length > 0 ? (
          <Say>{view.wrong.includes('day') ? 'The day of the payment is over.' : 'Fill in who pays. Klade remembers it.'}</Say>
        ) : view.count === 0 ? (
          <Say>There is nothing to pay yet.</Say>
        ) : (
          <Say tone="ok">The file is ready. Upload it in your internet bank and sign it there. Klade itself pays nothing.</Say>
        )}
        <Sums items={[['Payments', String(view.count)], ['Together', `${amount(view.total)}\u00a0EUR`]]} />
        {(stopped.length > 0 || look.length > 0) && (
          <Choice
            name="Show"
            options={[['all', `All: ${view.rows.length}`], ...(stopped.length ? [['stopped', `Not in the file: ${stopped.length}`]] : []), ...(look.length ? [['look', `To look at: ${look.length}`]] : [])]}
            value={tab}
            onChange={setTab}
          />
        )}
        {view.rows.length > 0 && (
          <div className="helper-table ledger-pay">
            <table>
              <thead>
                <tr>
                  <th aria-label="In the file" />
                  <th>Receiver</th>
                  <th>Account</th>
                  <th data-right>Amount</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.row} data-off={r.off || undefined}>
                    <td>
                      <Tick on={!r.off} busy={busy} onChange={() => send({ do: 'switch', row: r.row })} label="In the file" />
                    </td>
                    <td data-why={r.why.includes('no_name') || undefined}>
                      <Value kind="text" value={r.name} translate="no" aria-label="Receiver" onSave={(text) => edit(r, 'name', text)} />
                      {!r.off && [...r.why, ...r.note].length > 0 && (
                        <small className="ledger-why" data-stop={r.why.length > 0 || undefined}>
                          <Alert width={13} height={13} />
                          <span>
                            {[...r.why, ...r.note].map((k) => (
                              <span key={k}>{WHY[k]}</span>
                            ))}
                          </span>
                        </small>
                      )}
                    </td>
                    <td data-why={r.why.some((k) => ['no_iban', 'typo', 'country'].includes(k)) || undefined}>
                      <Value kind="text" value={four(r.iban)} translate="no" aria-label="Account" className="ledger-iban" onSave={(text) => edit(r, 'iban', text)} />
                      <small translate="no">{r.bank}</small>
                    </td>
                    <td data-right data-why={r.why.some((k) => ['no_amount', 'zero'].includes(k)) || undefined}>
                      <Value kind="number" value={amount(r.amount)} translate="no" aria-label="Amount" className="ledger-sum" onSave={(text) => edit(r, 'amount', text)} />
                    </td>
                    <td data-why={r.why.includes('no_text') || undefined}>
                      <Value kind="text" value={r.text} translate="no" aria-label="Details" onSave={(text) => edit(r, 'text', text)} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {view.all > view.rows.length && <p className="note">{`The first ${view.rows.length} of ${view.all}. All of them are in the Excel file.`}</p>}
          </div>
        )}
      </div>
    </div>
  )
}

/* ---- payslips --------------------------------------------------------------------------------- */
const PAID = { salary: 'Monthly salaries', hours: 'Pay by hours', upwards: 'Net pay is known' }

export function Slips({ job, view, send, busy }) {
  const id = useId()
  const { calc } = view
  const first = calc.fields.filter((f) => f.need || f.col != null || f.value !== '' || (f.picks.length > 0 && f.fixed) || calc.missing.includes(f.id))
  const rest = calc.fields.filter((f) => !first.includes(f))
  return (
    <div className="calc">
      <div className="calc-side">
        <Firm title="Your company" firm={view.firm} fields={['name', 'reg', 'street', 'city']} act="firm" send={send} busy={busy} />
        <section className="calc-box">
          <label className="calc-head" htmlFor={`${id}-calc`}>Pay</label>
          <select id={`${id}-calc`} className="calc-which" value={calc.calc} disabled={busy} onChange={(e) => send({ do: 'calc', text: e.target.value })}>
            {Object.entries(PAID).map(([k, name]) => (
              <option key={k} value={k}>{name}</option>
            ))}
          </select>
          {calc.tables.length > 1 && (
            <div className="calc-part">
              <label htmlFor={`${id}-table`}>Table</label>
              <select id={`${id}-table`} value={calc.table} disabled={busy} onChange={(e) => send({ do: 'table', n: Number(e.target.value) })}>
                {calc.tables.map((t, i) => (
                  <option key={i} value={i} translate="no">{t}</option>
                ))}
              </select>
            </div>
          )}
          <div className="calc-part">
            <label htmlFor={`${id}-day`}>Month</label>
            <Value id={`${id}-day`} kind="date" type="month" value={calc.day.slice(0, 7)} onSave={(v) => send({ do: 'day', text: `${v}-01` })} />
          </div>
          {first.map((f) => (
            <Part key={`${calc.calc}-${f.id}`} f={f} view={calc} send={send} busy={busy} />
          ))}
          {rest.length > 0 && (
            <details className="calc-more">
              <summary>{rest.length === 1 ? '1 more field' : `${rest.length} more fields`}</summary>
              {rest.map((f) => (
                <Part key={`${calc.calc}-${f.id}`} f={f} view={calc} send={send} busy={busy} />
              ))}
            </details>
          )}
        </section>
        <Columns
          title="On the payslip"
          names={[['name', 'Employee'], ['code', 'Personal code'], ['job', 'Position or department'], ...(calc.calc === 'hours' ? [] : [['hours', 'Hours in total'], ['overtime', 'Overtime hours'], ['night', 'Night hours'], ['holiday', 'Hours on public holidays']])]}
          heads={view.heads}
          cols={view.cols}
          send={send}
          busy={busy}
        >
          <div className="calc-part">
            <span className="ledger-label">Language of the payslips</span>
            <Choice name="Language of the payslips" options={LANGS} value={view.lang} disabled={busy} onChange={(text) => send({ do: 'lang', text })} />
          </div>
        </Columns>
        {calc.rates.length > 0 && <Rates view={calc} send={send} busy={busy} />}
      </div>
      <div className="calc-result" aria-busy={busy || undefined}>
        {calc.error ? (
          <p className="notice" data-tone="error" role="alert">
            <Alert width={16} height={16} />
            <span>{calc.error}</span>
          </p>
        ) : calc.missing.length > 0 ? (
          <Say>
            <span>Still missing: </span>
            <b translate="no">{calc.missing.map((m) => (calc.fields.find((f) => f.id === m) || { label: m }).label).join(', ')}</b>
          </Say>
        ) : view.taxless ? (
          <Say>A payslip needs the taxes. Turn on “taxes and net pay too”.</Say>
        ) : (
          !view.hours && view.people.length > 0 && <Say>By law a payslip also shows the hours worked. Choose the column with them under “On the payslip”.</Say>
        )}
        {view.people.length > 0 && (
          <div className="check ledger-slips" data-pages={job.slides > 0 || job.preview === 'working' || undefined}>
            <div>
              <h2>Who gets a payslip</h2>
              <ul className="helper-rows">
                {view.people.map((p) => (
                  <li key={p.row}>
                    <label>
                      <Tick on={!p.off} busy={busy} onChange={() => send({ do: 'switch', row: p.row })} />
                      <span translate="no">{p.name || p.row + 1}</span>
                      <small translate="no">{`${amount(p.net)}\u00a0EUR`}</small>
                    </label>
                  </li>
                ))}
              </ul>
              {view.notes.length > 0 && (
                <ul className="calc-notes">
                  {view.notes.map((n) => (
                    <li key={n} translate="no">{n}</li>
                  ))}
                </ul>
              )}
            </div>
            <PagePanel job={job} found={NONE} />
          </div>
        )}
      </div>
    </div>
  )
}

/* ---- reconciliation statements ----------------------------------------------------------------- */
export function Balance({ job, view, send, busy }) {
  const id = useId()
  const [all, setAll] = useState(false)
  const people = all ? view.partners : view.partners.slice(0, 60)
  return (
    <div className="calc">
      <div className="calc-side">
        <Firm title="Your company" firm={view.firm} fields={['name', 'reg', 'street', 'city']} act="firm" send={send} busy={busy} />
        <section className="calc-box">
          <h2>Statement</h2>
          <Choice name="The partners are" options={[['sells', 'Customers'], ['buys', 'Suppliers']]} value={view.sells ? 'sells' : 'buys'} disabled={busy} onChange={(text) => send({ do: 'side', text })} />
          <div className="calc-part">
            <label htmlFor={`${id}-start`}>From</label>
            <Value id={`${id}-start`} kind="date" value={view.start} onSave={(text) => send({ do: 'start', text })} />
          </div>
          <div className="calc-part">
            <label htmlFor={`${id}-end`}>To, the day of the balance</label>
            <Value id={`${id}-end`} kind="date" value={view.end} onSave={(text) => send({ do: 'end', text })} />
          </div>
          <div className="calc-part">
            <span className="ledger-label">Language of the statements</span>
            <Choice name="Language of the statements" options={LANGS} value={view.lang} disabled={busy} onChange={(text) => send({ do: 'lang', text })} />
          </div>
          <label className="ledger-tick">
            <Tick on={view.theirs} busy={busy} onChange={() => send({ do: 'theirs', off: view.theirs })} />
            <span>Empty columns for the numbers of the partner</span>
          </label>
        </section>
      </div>
      <div className="calc-result" aria-busy={busy || undefined}>
        <Sums items={[['Partners owe you', `${amount(view.owed)}\u00a0EUR`], ['You owe partners', `${amount(view.owing)}\u00a0EUR`]]} />
        {view.partners.length === 0 && <Say>No entries in this period.</Say>}
        {view.partners.length > 0 && (
          <div className="helper-table">
            <table>
              <thead>
                <tr>
                  <th aria-label="Make a statement" />
                  <th>Partner</th>
                  <th data-right>Open before</th>
                  <th data-right>Debit</th>
                  <th data-right>Credit</th>
                  <th data-right>Open now</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {people.map((p) => (
                  <tr key={p.n} data-off={p.off || undefined}>
                    <td>
                      <Tick on={!p.off} busy={busy} onChange={() => send({ do: 'switch', n: p.n })} label="Make a statement" />
                    </td>
                    <td>
                      <Value kind="text" value={p.name} translate="no" aria-label="Partner" onSave={(text) => send({ do: 'name', n: p.n, text })} />
                    </td>
                    <td data-right title={p.own != null ? 'With the amount you typed' : 'Type an amount that was open before the first entry of your files'}>
                      <Value kind="number" value={p.own != null ? amount(p.own) : p.before ? amount(p.before) : ''} placeholder={amount(0)} translate="no" aria-label="Open before" className="ledger-sum" onSave={(text) => send({ do: 'before', n: p.n, text })} />
                    </td>
                    <td data-right translate="no">{amount(p.debit)}</td>
                    <td data-right translate="no">{amount(p.credit)}</td>
                    <td data-right>
                      <b translate="no">{amount(Math.abs(p.after))}</b>
                      <small>{p.after > 0 ? 'owes you' : p.after < 0 ? 'you owe' : 'settled'}</small>
                    </td>
                    <td>
                      <button type="button" className="link" disabled={busy} onClick={() => send({ do: 'only', n: p.n })}>
                        Only this one
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {view.partners.length > people.length && (
              <button type="button" className="link" onClick={() => setAll(true)}>
                {`Show all ${view.partners.length}`}
              </button>
            )}
          </div>
        )}
        {view.count < view.partners.length && (
          <p className="note">
            <span>{view.count === 1 ? '1 statement.' : `${view.count} statements.`}</span>{' '}
            <button type="button" className="link" disabled={busy} onClick={() => send({ do: 'all' })}>
              Make one for everybody
            </button>
          </p>
        )}
        {view.loose.length > 0 && (
          <details className="ledger-loose">
            <summary>{view.loose.length === 1 ? '1 payment belongs to nobody in the list' : `${view.loose.length} payments belong to nobody in the list`}</summary>
            <ul>
              {view.loose.map((r) => (
                <li key={`${r.n}-${r.date}-${r.amount}`}>
                  <span translate="no">{date(r.date)}</span>
                  <span translate="no" title={r.doc}>{[r.party, r.doc].filter(Boolean).join(', ')}</span>
                  <b translate="no">{amount(r.amount)}</b>
                  <select value="" disabled={busy} aria-label="Belongs to" onChange={(e) => send({ do: 'give', row: r.n, n: Number(e.target.value) })}>
                    <option value="">Belongs to…</option>
                    {view.names.map((n, i) => (
                      <option key={i} value={i} translate="no">{n}</option>
                    ))}
                  </select>
                </li>
              ))}
            </ul>
          </details>
        )}
        <PagePanel job={job} found={NONE} />
      </div>
    </div>
  )
}

/* ---- partners in the public registers ----------------------------------------------------------- */
const STATE = { good: 'In order', look: 'Look at it', bad: 'Not in order', open: 'Not checked' }

export function Partners({ job, view, send, busy }) {
  const { helping, rows, count } = view
  const working = !!helping && helping.status === 'working'
  const [tab, setTab] = useState('all')
  const kinds = ['bad', 'look', 'open', 'good'].filter((k) => count[k])
  useEffect(() => {
    if (tab !== 'all' && tab !== 'book' && !count[tab]) setTab('all')
  }, [count])
  return (
    <div className="ledger-partners">
      <section className="calc-box">
        <header>
          <h2>{view.day ? `Checked on ${date(view.day)}` : 'Typing mistakes are checked. The registers are not asked yet.'}</h2>
          <button type="button" className="btn primary" disabled={busy || working} onClick={() => send({ do: 'online' })}>
            {view.day ? 'Check again' : 'Check online'}
          </button>
        </header>
        {working ? (
          <div role="status">
            <p className="run-msg note">{helping.message}</p>
            <span className="ledger-bar">
              <span style={{ width: `${Math.max(3, Math.round(100 * (helping.share || 0)))}%` }} />
            </span>
          </div>
        ) : (
          <p className="note">
            <span>Klade asks VIES of the European Union for the VAT number, and the open data of the Latvian company register and VID for the company. Only the numbers are sent, no names and no amounts.</span>
          </p>
        )}
      </section>
      <Choice name="Show" options={[['all', `All: ${rows.length}`], ...kinds.map((k) => [k, `${STATE[k]}: ${count[k]}`]), ['book', 'Excel file']]} value={tab} onChange={setTab} />
      {tab === 'book' ? (
        <Workbook job={job} />
      ) : (
        <div className="helper-table">
          <table>
            <thead>
              <tr>
                <th>Result</th>
                <th>Name in your list</th>
                <th>VAT or reg. no.</th>
                <th>In the register</th>
                <th aria-label="Remove" />
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) =>
                tab !== 'all' && r.how !== tab ? null : (
                  <tr key={`${r.vat}-${r.reg}-${i}`} data-how={r.how}>
                    <td data-why={r.how === 'bad' || r.how === 'look' || undefined}>
                      <b>{STATE[r.how]}</b>
                      {r.text && <small translate="no">{r.text}</small>}
                    </td>
                    <td translate="no">{r.name}</td>
                    <td>
                      <Value kind="text" value={r.vat || r.reg} disabled={working} translate="no" aria-label="VAT or reg. no." className="ledger-iban" onSave={(text) => send({ do: 'number', row: i, text })} />
                    </td>
                    <td>
                      <span translate="no">{r.real}</span>
                      {r.address && <small translate="no">{r.address}</small>}
                    </td>
                    <td>
                      <button type="button" className="icon-btn" disabled={busy || working || rows.length < 2} onClick={() => send({ do: 'drop', row: i })} aria-label="Remove" title="Remove">
                        <Bin width={15} height={15} />
                      </button>
                    </td>
                  </tr>
                ),
              )}
            </tbody>
          </table>
        </div>
      )}
      {view.cut && <p className="note">Klade takes the first 300 partners.</p>}
    </div>
  )
}
