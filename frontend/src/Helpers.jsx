import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { api } from './api.js'
import { PagePanel, RunView } from './CheckView.jsx'
import { ALL_EXTS, BOOK_EXTS, CONVERT_EXTS, MAIL_EXTS, PICTURE_EXTS, SOURCE_EXTS, STAMP_EXTS, SWAP_EXTS, bytes, extOf } from './format.js'
import { locale } from './i18n.js'
import { Alert, Bin, Check, Close, Copy, Page, Undo } from './Icons.jsx'
import BillView from './BillView.jsx'
import CalcView from './CalcView.jsx'
import Found, { FolderForm } from './Found.jsx'
import Hours from './Hours.jsx'
import Joined from './Joined.jsx'
import { Balance, Partners, Pay, Slips } from './Ledger.jsx'
import { JobFacts } from './JobCard.jsx'
import MatchView from './MatchView.jsx'
import { Accounts, Contract, Explain, FormView, Mail, Names, Receipts } from './Office.jsx'
import PageBoard from './PageBoard.jsx'
import { Digest, Minutes, Swap, ToWord } from './Paper.jsx'
import { DropZone, OpenResult } from './Sheets.jsx'
import Stamped from './Stamped.jsx'
import { ART } from './Start.jsx'
import { Workbook } from './SheetPreview.jsx'

/** The small jobs besides slides, workbooks and checks. ai: works only with a model. exts: what goes in. quiet: no chat beside it. */
export const HELPERS = {
  ask: { quiet: true, name: 'Ask a file', head: 'Ask a file', text: 'Answers with the sentence and the page they come from. Uses AI.', ai: true, exts: SOURCE_EXTS, start: 'Open the file', running: 'Reading', failure: 'That did not work' },
  proof: { name: 'Proofread or translate', head: 'Proofread or translate a Word file', text: 'Only the words change, the layout stays. Uses AI.', ai: true, exts: ['.docx'], running: 'Working on the text', failure: 'That did not work' },
  invoices: { name: 'Invoices', head: 'Put invoices into one table', text: 'Supplier, date, number, VAT and total in one Excel table.', exts: CONVERT_EXTS, start: 'Make the table', running: 'Reading the invoices', failure: 'That did not work' },
  bank: { name: 'Bank statement', head: 'Sort a bank statement', text: 'Payments by category, with the sums of each month.', exts: [...CONVERT_EXTS, '.xml'], start: 'Sort the payments', running: 'Reading the statement', failure: 'That did not work' },
  letters: { name: 'Letters', head: 'Write the same letter to many people', text: 'One for each row of an Excel table. Names and amounts are copied.', exts: ['.docx', ...BOOK_EXTS], start: 'Make the letters', running: 'Filling in the letters', failure: 'That did not work' },
  paid: { name: 'Paid or not', head: 'Which invoices are paid?', text: 'Your invoices against the bank statement.', exts: [...CONVERT_EXTS, '.xml'], start: 'Compare them', running: 'Looking for the payments', failure: 'That did not work' },
  dates: { name: 'Dates and deadlines', head: 'Put dates into your calendar', text: 'From contracts and letters, with a reminder.', exts: CONVERT_EXTS, start: 'Find the dates', running: 'Looking for dates', failure: 'That did not work' },
  hide: { name: 'Hide private data', head: 'Hide private data before you share a file', text: 'Names, codes, accounts and addresses, in a copy.', exts: ['.docx', '.pdf', '.txt', '.md', ...PICTURE_EXTS], start: 'Find private data', running: 'Looking for private data', failure: 'That did not work' },
  back: { quiet: true, name: 'Names back', head: 'Put the hidden names back', text: 'After somebody else or an AI worked on the file.', exts: ['.docx', '.txt', '.md'], start: 'Put the names back', running: 'Putting the names back', failure: 'That did not work' },
  next: { name: 'Next year’s report', head: 'Turn this year’s report into next year’s', text: 'New years, last year’s amounts, an empty column.', exts: ['.docx', ...BOOK_EXTS], start: 'Make the report', running: 'Moving the years', failure: 'That did not work' },
  pages: { name: 'PDF pages', head: 'Join, split and reorder PDF pages', text: 'Turn them, leave some out, add numbers.', exts: ['.pdf', ...PICTURE_EXTS], start: 'Show the pages', running: 'Putting the pages together', failure: 'That did not work' },
  match: { name: 'Match two lists', head: 'Match two lists', text: 'Missing rows and different amounts, by number and amount.', exts: CONVERT_EXTS, start: 'Match them', running: 'Comparing the lists', failure: 'That did not work' },
  calc: { name: 'Calculate', head: 'Calculate with a table', text: 'Salaries, VAT, late interest and more, from the columns of a table.', exts: CONVERT_EXTS, start: 'Calculate', running: 'Reading the table', failure: 'That did not work' },
  pay: { name: 'Payment file', head: 'Make a payment file for your bank', text: 'Salaries or bills in one file for the internet bank. Every account is checked.', exts: CONVERT_EXTS, start: 'Read the list', running: 'Reading the table', failure: 'That did not work' },
  slips: { name: 'Payslips', head: 'Make payslips', text: 'One page for each employee, from a list of salaries.', exts: CONVERT_EXTS, start: 'Make the payslips', running: 'Making the payslips', failure: 'That did not work' },
  balance: { name: 'Reconciliation statements', head: 'Make reconciliation statements', text: 'Invoices, payments and the balance of every partner, ready to sign.', exts: [...CONVERT_EXTS, '.xml'], start: 'Make the statements', running: 'Adding up the accounts', failure: 'That did not work' },
  partners: { name: 'Check partners', head: 'Are the VAT numbers of your partners valid?', text: 'VAT numbers and Latvian companies, against the public registers.', exts: CONVERT_EXTS, start: 'Find the numbers', running: 'Looking for the numbers', failure: 'That did not work' },
  bill: { name: 'Make an invoice', head: 'Make an invoice', text: 'As PDF, Word and XML. Your buyers are remembered.', exts: [], running: 'Getting the form ready', failure: 'That did not work' },
  write: { quiet: true, name: 'New file', head: 'What should the file be about?', text: 'The AI writes a recipe, a plan or a letter, also from a file of yours.', ai: true, exts: SOURCE_EXTS, start: 'Write it', running: 'Writing', failure: 'That did not work' },
  receipts: { name: 'Receipts', head: 'Put receipts into a table of expenses', text: 'Photos of receipts: shop, date, VAT, total and category.', exts: CONVERT_EXTS, start: 'Make the table', running: 'Reading the receipts', failure: 'That did not work' },
  accounts: { name: 'Accounts', head: 'Propose accounts for the bookkeeping', text: 'Debit and credit for invoices and payments. You confirm, Klade remembers.', exts: [...CONVERT_EXTS, '.xml'], start: 'Propose the accounts', running: 'Looking for the accounts', failure: 'That did not work' },
  explain: { name: 'Explain the numbers', head: 'Why did the numbers change?', text: 'What raised or lowered the profit, and a draft of the management report.', exts: CONVERT_EXTS, start: 'Explain them', running: 'Reading the numbers', failure: 'That did not work' },
  contract: { name: 'Read a contract', head: 'Read a contract in plain words', text: 'Costs, notice periods and unusual terms, each with its sentence.', exts: CONVERT_EXTS, start: 'Read it', running: 'Reading the contract', failure: 'That did not work' },
  form: { name: 'Fill in a form', head: 'Fill in a Word form', text: 'From your other files. Shows where each answer comes from.', exts: SOURCE_EXTS, start: 'Fill it in', running: 'Filling in the form', failure: 'That did not work' },
  names: { name: 'Name files', head: 'Give files names that say what is in them', text: 'scan0042.pdf becomes 2026-03-12 Harbour Tools 242 EUR.pdf.', exts: ALL_EXTS, start: 'Find names', running: 'Looking into the files', failure: 'That did not work' },
  word: { quiet: true, name: 'Word', head: 'Turn a PDF or a scan into a Word file', text: 'A file you can change, laid out like the pages.', exts: ['.pdf', ...PICTURE_EXTS], start: 'Make the Word file', running: 'Reading the pages', failure: 'That did not work' },
  digest: { name: 'Summary', head: 'Sum up a long file on one page', text: 'The most important points, each with its page. Uses AI.', ai: true, exts: SOURCE_EXTS, start: 'Sum it up', running: 'Reading the file', failure: 'That did not work' },
  minutes: { name: 'Meeting minutes', head: 'Turn notes into the minutes of a meeting', text: 'Decisions, tasks and dates, from rough notes. Uses AI.', ai: true, exts: SOURCE_EXTS, start: 'Write the minutes', running: 'Putting the notes in order', failure: 'That did not work' },
  swap: { name: 'Change in many files', head: 'Make the same change in many files', text: 'A new address, name or year, in all files at once.', exts: SWAP_EXTS, start: 'Open the files', running: 'Reading the files', failure: 'That did not work' },
  hours: { name: 'Timesheet', head: 'Make a timesheet', text: 'The hours of every employee, with holidays and vacations.', exts: CONVERT_EXTS, start: 'Make the timesheet', running: 'Getting the month ready', failure: 'That did not work' },
  join: { name: 'Join tables', head: 'Make one table out of many', text: 'The rows of all files under each other, with sums by file.', exts: CONVERT_EXTS, start: 'Join them', running: 'Reading the tables', failure: 'That did not work' },
  stamp: { name: 'Stamp and sign', head: 'Put a stamp or a signature on pages', text: '“True copy”, “Paid”, your signature, page numbers or a watermark.', exts: STAMP_EXTS, start: 'Show the pages', running: 'Putting the stamp on the pages', failure: 'That did not work' },
  find: { quiet: true, name: 'Find in files', head: 'Find something in all files of a folder', text: 'Words, amounts and dates, also inside of scans.', exts: [], start: 'Search', running: 'Reading the folder', failure: 'That did not work' },
  mail: { name: 'Answer an e-mail', head: 'Read and answer an e-mail', text: 'The main points, and a draft of your answer. Uses AI.', ai: true, exts: MAIL_EXTS, start: 'Read it', running: 'Reading the e-mail', failure: 'That did not work' },
}

export const LANGUAGES = ['English', 'Latvian', 'Russian', 'Lithuanian', 'Estonian', 'German', 'Polish', 'Ukrainian', 'French', 'Spanish']
const OUTPUTS = [
  ['docx', 'Word'],
  ['pdf', 'PDF'],
  ['xlsx', 'Excel'],
  ['pptx', 'Slides'],
]
const EXAMPLES = ['How to make an apple pie with cinnamon, for 8 people', 'Packing list for a week in the mountains with two children', 'Letter to the landlord: the heating has been broken since Monday', 'Training plan for running 5 km in eight weeks']
const FROM_FILE = ['Letter to the owners: how the year went', 'Management report from the numbers of this report', 'Summary on one page for somebody who has no time', 'E-mail to the client with the most important points']
const QUESTIONS = ['What is this about?', 'What are the most important points?', 'Which dates and deadlines are in it?', 'Which amounts have to be paid, and by when?']

export const NONE = [] // nothing is marked on the pages

export const amount = (v) => (v == null ? '' : v.toLocaleString(locale() || 'en', { minimumFractionDigits: 2, maximumFractionDigits: 2 }))
export const date = (iso) => (iso ? iso.split('-').reverse().join('.') : '')

/** What was clicked is shown at once, before Klade has done it. */
function useClicked(value, busy) {
  const [clicked, setClicked] = useState(null)
  useEffect(() => {
    if (!busy) setClicked(null)
  }, [value, busy])
  return [clicked === null ? value : clicked, setClicked]
}

export function Tick({ on, busy, onChange, label, own }) {
  // own: the label is a word of the user
  const [shown, click] = useClicked(on, busy)
  return (
    <input
      type="checkbox"
      checked={shown}
      disabled={busy}
      translate={own ? 'no' : undefined}
      aria-label={label}
      onChange={() => {
        click(!on)
        onChange()
      }}
    />
  )
}

export function Choice({ name, options, value, onChange, disabled }) {
  const id = useId()
  const [shown, click] = useClicked(value, disabled)
  return (
    <div className="seg seg-sm" role="radiogroup" aria-label={name}>
      {options.map(([v, label]) => (
        <label key={v}>
          <input
            type="radio"
            name={id}
            checked={shown === v}
            disabled={disabled}
            onChange={() => {
              click(v)
              onChange(v)
            }}
          />
          <span>{label}</span>
        </label>
      ))}
    </div>
  )
}

const CAN_PASTE = ['ask', 'proof', 'hide', 'back', 'dates', 'contract', 'mail', 'partners', 'digest', 'minutes'] // the others need tables or pages

const NO_AI = {
  letters: 'No AI takes part here, so every value is the one of your table.',
  next: 'No AI takes part here. Your own file stays as it is.',
  pages: 'No AI takes part here. Nothing on the pages is changed.',
  back: 'No AI takes part here. The names never left this computer.',
  match: 'No AI takes part here. The amounts are the ones of your files.',
  calc: 'No AI takes part here. Klade calculates with the official rates and writes live formulas.',
  pay: 'No AI takes part here. Klade only writes the file, you upload and sign it in your bank.',
  slips: 'No AI takes part here. Klade calculates with the official rates.',
  word: 'No AI takes part here, so no word is made up. Text of scans is read by the text recognition.',
  swap: 'No AI takes part here. Your own files stay as they are, Klade changes copies.',
  join: 'No AI takes part here. Every value is copied from your files.',
  stamp: 'No AI takes part here. Your own file stays as it is, the stamp lies on top of a copy.',
  find: 'Nothing leaves this computer. Klade remembers the words of the files here, so the next search is quick.',
  partners: 'No AI takes part here. The registers are asked only when you press the button for it.',
}

/** Enter sends, Shift + Enter makes a new line. */
export const onEnter = (send) => (e) => {
  if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return
  e.preventDefault()
  send()
}

/* ---- before it starts ----------------------------------------------------------------------------- */
function Files({ files, exts, onFiles, title, hint, one }) {
  const add = (list) => onFiles([...files, ...[...list].filter((f) => !files.some((x) => x.name === f.name && x.size === f.size))].slice(0, 30))
  return (
    <>
      {files.length > 0 && (
        <ul className="start-files">
          {files.map((f, i) => (
            <li key={`${f.name}-${i}`} className="start-file">
              <Page width={files.length > 1 ? 20 : 26} height={files.length > 1 ? 20 : 26} />
              <span className="start-name" translate="no">{f.name}</span>
              <span className="chip-meta">{bytes(f.size)}</span>
              <button type="button" className="icon-btn" onClick={() => onFiles(files.filter((x) => x !== f))} aria-label={`Remove ${f.name}`} title="Remove">
                <Close width={16} height={16} />
              </button>
            </li>
          ))}
        </ul>
      )}
      {one ? files.length === 0 && <DropZone exts={exts} onFile={(f) => onFiles([f])} title={title} hint={hint} /> : <DropZone exts={exts} onFiles={add} title={files.length ? 'Add more files' : title} hint={hint} compact={files.length > 0} />}
    </>
  )
}

const SLOTS = {
  letters: [
    ['The letter', 'Drop the Word file here', 'Write the name of a column in braces where its value belongs, like {Name}. A letter that is already filled in for one of the rows works too.'],
    ['The table', 'Drop the Excel file here', 'One row for each letter. The first row names the columns.'],
  ],
  next: [
    ['This year’s report', 'Drop the Word file here', 'Its amounts move into the column of last year.'],
    ['The new amounts (optional)', 'Drop the Excel file here', 'Names of the rows in one column, amounts of the new year in another. They are filled in where the names are the same.'],
  ],
  match: [
    ['First list', 'Drop the first list here', 'For example your own ledger. Excel, CSV, Word or PDF.'],
    ['Second list', 'Drop the second list here', 'For example the statement of a supplier. One file with two tables works too.'],
  ],
}

/** A Word file on the left, a table on the right. */
function TwoFiles({ mode, files, onFiles }) {
  const lists = mode === 'match'
  const letter = lists ? files[0] : files.find((f) => extOf(f.name) === '.docx')
  const table = lists ? files[1] : files.find((f) => BOOK_EXTS.includes(extOf(f.name)))
  const put = (a, b) => onFiles([a, b].filter(Boolean))
  const slot = (file, exts, set, [name, title, hint]) => (
    <div>
      <h2>{name}</h2>
      {file ? (
        <div className="start-file">
          <Page width={26} height={26} />
          <span className="start-name" translate="no">{file.name}</span>
          <button type="button" className="icon-btn" onClick={() => set(null)} aria-label={`Remove ${file.name}`} title="Remove">
            <Close width={16} height={16} />
          </button>
        </div>
      ) : (
        <DropZone exts={exts} onFile={set} title={title} hint={hint} compact />
      )}
    </div>
  )
  return (
    <div className="helper-two">
      {slot(letter, lists ? CONVERT_EXTS : ['.docx'], (f) => put(f, table), SLOTS[mode][0])}
      {slot(table, lists ? CONVERT_EXTS : BOOK_EXTS, (f) => put(letter, f), SLOTS[mode][1])}
    </div>
  )
}

/** What the user said not to correct any more. */
function NeverAgain() {
  const [list, setList] = useState([])
  useEffect(() => {
    api
      .words()
      .then(setList)
      .catch(() => {})
  }, [])
  if (!list.length) return null
  return (
    <details className="helper-left">
      <summary>{list.length === 1 ? '1 correction is never suggested' : `${list.length} corrections are never suggested`}</summary>
      <ul className="never">
        {list.map(([a, b]) => (
          <li key={`${a}-${b}`}>
            <span translate="no">{b ? `${a} → ${b}` : a}</span>
            <button type="button" className="link" onClick={() => api.forgetWord(a, b).then(setList).catch(() => {})}>
              Allow again
            </button>
          </li>
        ))}
      </ul>
    </details>
  )
}

/** Names back is the second half of another job, and nobody can know that. */
function HowBack() {
  const [known, setKnown] = useState(null)
  useEffect(() => {
    api
      .recent()
      .then((all) => setKnown(all.filter((d) => d.mode === 'hide').map((d) => d.title)))
      .catch(() => {})
  }, [])
  return (
    <div className="helper-how">
      <ol>
        <li>“Hide private data” puts [Person 1] or a black bar in the place of every name.</li>
        <li>An AI or somebody else works on that file.</li>
        <li>You drop the changed file here, and the names come back.</li>
      </ol>
      {known &&
        (known.length ? (
          <p className="note">
            Klade knows the names for: <span translate="no">{[...new Set(known)].slice(0, 6).join(', ')}</span>
          </p>
        ) : (
          <p className="note">So far no names were hidden. Start with “Hide private data”.</p>
        ))}
    </div>
  )
}

function Setup({ mode, files, onFiles, text, onText, pasting, onPasting, opts, onOpts, ready, onOpenSettings, onExample, starting, error, onStart }) {
  const id = useId()
  const h = HELPERS[mode]
  const set = (more) => onOpts({ ...opts, ...more })
  const translating = opts.task === 'translate'
  let missing = ''
  const needs = h.ai && !ready && (mode !== 'proof' || translating) // typing mistakes are found with a dictionary
  if (needs) missing = 'This needs the AI.'
  else if (mode === 'find') missing = (opts.folder || '').trim() ? '' : 'Choose a folder first.'
  else if (mode === 'write') missing = opts.request.trim() ? '' : 'Say what the file should be about.'
  else if (mode === 'letters') missing = files.some((f) => extOf(f.name) === '.docx') && files.some((f) => BOOK_EXTS.includes(extOf(f.name))) ? '' : 'Both files are needed.'
  else if (mode === 'next') missing = files.some((f) => extOf(f.name) === '.docx') ? '' : 'Add this year’s report as a Word file.'
  else if (mode === 'match') missing = files.length ? '' : 'Add the two lists.'
  else if (mode === 'paid') missing = files.length > 1 ? '' : 'Add the invoices and the bank statement.'
  else if (mode === 'form') missing = files.some((f) => extOf(f.name) === '.docx') ? '' : 'Add the form as a Word file.'
  else if (pasting ? !text.trim() : !files.length) missing = pasting ? 'Paste the text first.' : 'Add a file first.'
  else if (mode === 'proof' && translating && !opts.language.trim()) missing = 'Choose the language.'
  const go = () => !missing && !starting && onStart(opts)
  return (
    <section className="start helper-setup" aria-labelledby={`${id}-h`}>
      <h1 id={`${id}-h`}>{h.head}</h1>
      <div className="ready-in">
        <div className="ready-main">
          {mode === 'find' ? (
            <FolderForm opts={opts} set={set} onGo={go} />
          ) : SLOTS[mode] ? (
            <TwoFiles mode={mode} files={files} onFiles={onFiles} />
          ) : mode === 'write' ? (
            <>
              <textarea
                className="helper-wish"
                value={opts.request}
                maxLength={4000}
                rows={4}
                autoFocus
                aria-label="What should the file be about?"
                placeholder="For example: how to make an apple pie with cinnamon, for 8 people"
                onChange={(e) => set({ request: e.target.value })}
                onKeyDown={onEnter(go)}
              />
              {!opts.request.trim() && (
                <div className="helper-ideas">
                  {(files.length ? FROM_FILE : EXAMPLES).map((x) => (
                    <button key={x} type="button" className="btn ghost" onClick={(e) => set({ request: e.currentTarget.textContent })}>
                      {x}
                    </button>
                  ))}
                </div>
              )}
              <div className="helper-source">
                <h2>From a file (optional)</h2>
                <Files files={files} exts={h.exts} onFiles={(list) => onFiles(list.slice(0, 1))} one title="Drop a file here" hint="Names and numbers are then taken from it, for example from a report or a contract." />
              </div>
            </>
          ) : pasting ? (
            <div className="start-paste">
              <textarea value={text} onChange={(e) => onText(e.target.value)} placeholder="Paste the text here" aria-label="Text" rows={8} autoFocus />
              <button type="button" className="link" onClick={() => onPasting(false)}>
                Use a file instead
              </button>
            </div>
          ) : (
            <Files
              files={files}
              exts={h.exts}
              onFiles={onFiles}
              one={['proof', 'hide', 'back', 'explain', 'mail'].includes(mode)}
              title={{ proof: 'Drop the Word file here', receipts: 'Drop all receipts here', accounts: 'Drop invoices and statements here', explain: 'Drop the report here', contract: 'Drop the contract here', form: 'Drop the form and your files here', names: 'Drop all files here', mail: 'Drop the e-mail here', invoices: 'Drop all invoices here', bank: 'Drop the statement here', paid: 'Drop the invoices and the statement here', pages: 'Drop the files here', swap: 'Drop all files here', join: 'Drop all tables here', stamp: 'Drop the files here', minutes: 'Drop your notes here' }[mode] || 'Drop the file here'}
              hint={
                {
                  ask: 'A contract, a report, a manual. One file or several.',
                  proof: 'A copy is made, your own file stays as it is.',
                  invoices: 'PDF, scans, photos, Word or XML. Up to 30 at once.',
                  bank: 'Excel, CSV or XML from the online bank works best. A PDF works too.',
                  paid: 'Invoices as PDF, photos, XML or one Excel list. The statement as Excel, CSV or XML. Klade sees which is which.',
                  dates: 'A contract, a letter, a decision. One file or several.',
                  pay: 'A list with names, accounts and amounts, in Excel, CSV, Word or PDF.',
                  slips: 'The list you calculate salaries from: name, gross pay, dependants, hours.',
                  balance: 'An account card with debit and credit, or invoices and the bank statement.',
                  partners: 'A list of customers or suppliers with VAT or registration numbers.',
                  hide: 'Word, PDF, text or a photo. A copy is made, your own file stays as it is.',
                  pages: 'PDFs and photos, up to 30 files.',
                  back: 'Word or text with places like [Person 1], or with black bars.',
                  receipts: 'Photos from your phone, scans or PDFs. Up to 30 at once.',
                  accounts: 'Invoices, and the bank statement as Excel, CSV or XML. Your own list of accounts can be among them.',
                  explain: 'An annual report as Word, PDF or Excel. Any table with two years or two months works too.',
                  contract: 'Word, PDF or photos. One contract, with its annexes if there are any.',
                  form: 'The empty form as a Word file, and the files the answers stand in.',
                  names: 'Invoices, receipts, contracts, statements, letters. Up to 30 at once.',
                  word: 'PDFs, scans or photos, up to 30 files.',
                  digest: 'A report, a contract, a law, a manual. One file or several.',
                  minutes: 'Rough notes in any order, as text, Word, PDF or a photo.',
                  swap: 'Word, Excel, PowerPoint and text files, up to 30 at once.',
                  join: 'Excel, CSV, Word or PDF, up to 30 files. One Excel file with many sheets works too.',
                  stamp: 'PDFs, scans, photos, Word or Excel, up to 30 files.',
                  mail: 'Save it from Outlook or your mail program as .msg or .eml, or paste its text.',
                }[mode]
              }
            />
          )}
          {!pasting && !files.length && CAN_PASTE.includes(mode) && (
            <button type="button" className="link start-link" onClick={() => onPasting(true)}>
              Paste text instead
            </button>
          )}
          {mode === 'back' && <HowBack />}
          {mode === 'proof' && !translating && <NeverAgain />}
          <div className="helper-form">
            {mode === 'proof' && (
              <>
                <Choice name="What to do" options={[['proof', 'Correct mistakes'], ['translate', 'Translate']]} value={translating ? 'translate' : 'proof'} onChange={(task) => set({ task })} />
                {translating && (
                  <label className="field">
                    <span className="label">Into which language?</span>
                    <select value={LANGUAGES.includes(opts.language) ? opts.language : ''} onChange={(e) => set({ language: e.target.value })}>
                      <option value="" disabled>
                        Choose
                      </option>
                      {LANGUAGES.map((l) => (
                        <option key={l} value={l}>
                          {l}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                <label className="field helper-grow">
                  <span className="label">Anything special? (optional)</span>
                  <input value={opts.request} maxLength={400} onChange={(e) => set({ request: e.target.value })} onKeyDown={onEnter(go)} placeholder={translating ? 'For example: polite form, keep the names of the departments' : 'For example: more formal, use “you” instead of “we”'} />
                </label>
              </>
            )}
            {(mode === 'form' || mode === 'mail') && (
              <label className="field helper-grow">
                <span className="label">{mode === 'form' ? 'What Klade cannot find in the files (optional)' : 'What should the answer say? (optional)'}</span>
                <textarea value={opts.request} rows={3} maxLength={2000} onChange={(e) => set({ request: e.target.value })} placeholder={mode === 'form' ? 'For example: Contact person: Anna Miller' : 'For example: yes, but only after Wednesday'} />
              </label>
            )}
            {mode === 'digest' && (
              <>
                <div className="field">
                  <span className="label">Length</span>
                  <Choice name="Length" options={[['short', 'Short'], ['normal', 'Normal'], ['long', 'Long']]} value={opts.task || 'normal'} onChange={(task) => set({ task })} />
                </div>
                <label className="field helper-grow">
                  <span className="label">What matters most to you? (optional)</span>
                  <input value={opts.request} maxLength={300} onChange={(e) => set({ request: e.target.value })} onKeyDown={onEnter(go)} placeholder="For example: costs and deadlines" />
                </label>
              </>
            )}
            {(mode === 'digest' || mode === 'minutes') && (
              <label className="field">
                <span className="label">Language</span>
                <select value={opts.tongue || ''} onChange={(e) => set({ tongue: e.target.value })}>
                  <option value="">{mode === 'digest' ? 'Like this window' : 'Like the notes'}</option>
                  {LANGUAGES.map((l) => (
                    <option key={l} value={l}>
                      {l}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {mode === 'write' && (
              <>
                <div className="field">
                  <span className="label">Make it</span>
                  <Choice name="Make it" options={OUTPUTS} value={opts.output} onChange={(output) => set({ output })} />
                </div>
                <div className="field">
                  <span className="label">Length</span>
                  <Choice name="Length" options={[['short', 'Short'], ['normal', 'Normal'], ['long', 'Detailed']]} value={opts.task || 'normal'} onChange={(task) => set({ task })} />
                </div>
              </>
            )}
          </div>
          <div className="row">
            <button type="button" className="btn primary" disabled={!!missing || starting} onClick={go}>
              {mode === 'proof' ? (translating ? 'Translate' : 'Find mistakes') : h.start}
            </button>
            {missing && <span className="reason">{missing}</span>}
            {needs && (
              <button type="button" className="link" onClick={onOpenSettings}>
                Open settings
              </button>
            )}
          </div>
          {mode === 'write' && <p className="note">{files.length ? 'Numbers that do not stand in your file will be marked. Read the result before you use it.' : 'The AI writes from what it knows. Klade cannot check that, so read the file before you use it.'}</p>}
          {mode === 'proof' && !translating && !ready && <p className="note">Without AI only words are looked up in a dictionary, in Latvian, English and Russian. Commas and endings need the AI.</p>}
          {!h.ai && !NO_AI[mode] && <p className="note">{ready ? 'The AI helps where the rules of Klade are not enough. Amounts and dates are always copied from the file.' : 'Works without AI. With a model it finds more.'}</p>}
          {NO_AI[mode] && <p className="note">{NO_AI[mode]}</p>}
          {error && (
            <p className="notice" data-tone="error" role="alert">
              <Alert width={16} height={16} />
              <span>{error}</span>
            </p>
          )}
        </div>
        <aside className="ready-side job-facts" aria-label="About this job">
          <svg viewBox="0 0 64 40" aria-hidden="true">
            {ART[mode]}
          </svg>
          <JobFacts id={mode} />
          {onExample && !files.length && !pasting && (
            <button type="button" className="btn ghost" disabled={starting} onClick={onExample}>
              {mode === 'find' ? 'Try it with example files' : 'Take an example file'}
            </button>
          )}
        </aside>
      </div>
    </section>
  )
}

/* ---- questions ------------------------------------------------------------------------------------ */
function Ask({ job, view, send, busy }) {
  const [text, setText] = useState('')
  const [at, setAt] = useState(null) // the quote that is shown on the page: "2.0"
  const end = useRef(null)
  const { talk, helping, heads } = view
  const working = helping && helping.status === 'working'
  const found = talk.flatMap((t, i) => t.places.map((p, k) => ({ id: `${i}.${k}`, own: true, title: p.quote, page: p.leaf, box: p.box, level: 'look' })))
  const now = found.find((f) => f.id === at) || null
  useEffect(() => {
    const last = talk[talk.length - 1]
    setAt(last && last.places.length ? `${talk.length - 1}.0` : null)
    if (end.current) end.current.scrollIntoView({ block: 'nearest' })
  }, [talk.length])
  const ask = (q = text) => {
    if (!q.trim() || busy) return
    setText('')
    send({ do: 'ask', text: q })
  }
  const ideas = [...(heads || []).slice(0, 2).map((h) => `What does the file say about “${h}”?`), ...QUESTIONS]
  return (
    <div className="check" data-pages={view.pages || undefined}>
      <div className="check-list talk">
        {talk.length === 0 && !working && <p className="check-none">Ask something about {view.names.length > 1 ? 'these files' : 'this file'}.</p>}
        {talk.map((t, i) => (
          <article key={i} className="talk-one">
            <h3 translate="no">
              {t.q}
              <button type="button" className="icon-btn" disabled={busy} onClick={() => send({ do: 'drop', n: i })} aria-label="Remove this question" title="Remove this question">
                <Close width={14} height={14} />
              </button>
            </h3>
            {t.answer ? (
              t.answer.split('\n').map((x, k) => (
                <p key={k} translate="no">
                  {x}
                </p>
              ))
            ) : t.note === 'number' ? (
              <p className="talk-none">The answer of the AI had a number that is not in the file, so it is left out. This is the place it looked at:</p>
            ) : (
              <p className="talk-none">{view.names.length > 1 ? 'The files do not say this.' : 'The file does not say this.'} Try other words.</p>
            )}
            {t.places.map((p, k) => (
              <button key={k} type="button" className="talk-place" aria-pressed={at === `${i}.${k}`} onClick={() => setAt(`${i}.${k}`)}>
                <q translate="no">{p.quote}</q>
                <small>
                  {view.names.length > 1 && <span translate="no">{p.file} </span>}
                  {p.page ? <span>{`page ${p.page}`}</span> : p.heading ? <span translate="no">{p.heading}</span> : null}
                </small>
              </button>
            ))}
          </article>
        ))}
        {working && (
          <article className="talk-one" aria-live="polite">
            <h3 translate="no">{helping.text}</h3>
            <p className="talk-none">{helping.message}</p>
          </article>
        )}
        <form
          className="talk-form"
          ref={end}
          onSubmit={(e) => {
            e.preventDefault()
            ask()
          }}
        >
          <textarea value={text} rows={2} maxLength={1000} onChange={(e) => setText(e.target.value)} onKeyDown={onEnter(() => ask())} placeholder="Your question" aria-label="Your question" autoFocus />
          {working ? (
            <button type="button" className="btn ghost" onClick={() => api.stopChat(job.id).catch(() => {})}>
              Stop
            </button>
          ) : (
            <button type="submit" className="btn primary" disabled={!text.trim() || busy}>
              Ask
            </button>
          )}
        </form>
        {!working && talk.length < 2 && (
          <div className="helper-ideas">
            {ideas.slice(0, 5).map((q) => (
              <button key={q} type="button" className="btn ghost" disabled={busy} onClick={(e) => ask(e.currentTarget.textContent)}>
                {q}
              </button>
            ))}
          </div>
        )}
      </div>
      {view.pages && <PagePanel job={job} found={found} now={now} count={view.leaves} onPick={(i) => setAt(found[i].id)} />}
    </div>
  )
}

/* ---- invoices ------------------------------------------------------------------------------------- */
const INVOICE = [
  ['supplier', 'Supplier'],
  ['number', 'Invoice'],
  ['date', 'Date'],
  ['due', 'Due'],
  ['net', 'Net'],
  ['vat', 'VAT'],
  ['total', 'Total'],
  ['currency', 'Currency'],
]
const MONEY = ['net', 'vat', 'total']
const shownAs = (field, v) => (MONEY.includes(field) ? amount(v) : field === 'date' || field === 'due' ? date(v) : v || '')

export function EditCell({ value, right, why, busy, label, onSave }) {
  const [draft, setDraft] = useState(null)
  const done = () => {
    if (draft !== null && draft.trim() !== value) onSave(draft.trim())
    setDraft(null)
  }
  return (
    <td data-right={right || undefined} data-why={why ? true : undefined} title={why || undefined}>
      {draft === null ? (
        <button type="button" translate="no" disabled={busy} onClick={() => setDraft(value)} aria-label={`${label}: ${value || '-'}`}>
          {value || '\u2013'}
        </button>
      ) : (
        <input
          autoFocus
          value={draft}
          aria-label={label}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={done}
          onKeyDown={(e) => {
            if (e.key === 'Enter') done()
            if (e.key === 'Escape') setDraft(null)
          }}
        />
      )}
    </td>
  )
}

function Invoices({ view, send, busy }) {
  return (
    <div className="helper-table">
      <table>
        <thead>
          <tr>
            <th>File</th>
            {INVOICE.map(([f, name]) => (
              <th key={f} data-right={MONEY.includes(f) || undefined}>
                {name}
              </th>
            ))}
            <th>Remark</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {view.rows.map((r, i) => (
            <tr key={`${r.file}-${r.page}-${i}`}>
              <td className="helper-file" translate="no" title={r.file}>
                {r.file}
                {r.page ? `, ${r.page}` : ''}
              </td>
              {INVOICE.map(([f, name]) => (
                <EditCell key={f} value={shownAs(f, r[f])} right={MONEY.includes(f)} why={r.why[f]} busy={busy} label={name} onSave={(text) => send({ do: 'set', row: i, field: f, text })} />
              ))}
              <td className="helper-why" translate="no">
                {[...new Set(Object.values(r.why))].join('. ')}
              </td>
              <td>
                <button type="button" className="icon-btn" disabled={busy} onClick={() => send({ do: 'drop', row: i })} aria-label="Remove this row" title="Remove this row">
                  <Bin width={16} height={16} />
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="note">Click a value to change it. The Excel file changes with it.</p>
    </div>
  )
}

/* ---- bank statement --------------------------------------------------------------------------------- */
function Bank({ view, send, busy }) {
  const [all, setAll] = useState(false)
  const { groups, names, adds, cats, months, currency } = view
  const most = Math.max(...cats.map(([, v]) => Math.abs(v)), 1)
  const shown = all ? groups : groups.slice(0, 40)
  return (
    <div className="check helper-bank">
      <div>
        {adds && (
          <p className="notice" data-tone={Math.abs(adds.right - adds.end) < 0.01 ? 'ok' : 'warn'}>
            {Math.abs(adds.right - adds.end) < 0.01 ? <Check width={16} height={16} /> : <Alert width={16} height={16} />}
            <span>
              {Math.abs(adds.right - adds.end) < 0.01
                ? `All payments were read: the balance at the start and the payments come to the balance at the end, ${amount(adds.end)}.`
                : `The payments do not lead from the first balance to the last one: ${amount(adds.right)} instead of ${amount(adds.end)}. Compare with the statement.`}
            </span>
          </p>
        )}
        <h2>Who gets which category</h2>
        <p className="note">Klade remembers what you choose, also for the next statement.</p>
        <div className="helper-table">
          <table>
            <thead>
              <tr>
                <th>Partner</th>
                <th data-right>Number</th>
                <th data-right>Sum</th>
                <th>Category</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((g) => (
                <tr key={g.key}>
                  <td translate="no">{g.name}</td>
                  <td data-right>{g.count}</td>
                  <td data-right translate="no">
                    {amount(g.sum)}
                  </td>
                  <td data-why={g.by ? undefined : true}>
                    <select value={g.category} disabled={busy} translate="no" aria-label="Category" onChange={(e) => send({ do: 'category', key: g.key, category: e.target.value })}>
                      {Object.entries(names).map(([k, name]) => (
                        <option key={k} value={k} translate="no">
                          {name}
                        </option>
                      ))}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {shown.length < groups.length && (
          <button type="button" className="btn ghost" onClick={() => setAll(true)}>
            Show all {groups.length}
          </button>
        )}
      </div>
      <div className="helper-sums">
        <dl>
          <div>
            <dt>Money in</dt>
            <dd translate="no">
              {amount(view.in)} {currency}
            </dd>
          </div>
          <div>
            <dt>Money out</dt>
            <dd translate="no">
              {amount(view.out)} {currency}
            </dd>
          </div>
        </dl>
        <h2>By category</h2>
        <ul className="helper-bars">
          {cats.map(([k, v]) => (
            <li key={k} data-in={v > 0 || undefined}>
              <span translate="no">{names[k]}</span>
              <b translate="no">{amount(v)}</b>
              <i style={{ width: `${Math.max(1, (100 * Math.abs(v)) / most)}%` }} aria-hidden="true" />
            </li>
          ))}
        </ul>
        {months.length > 1 && (
          <>
            <h2>By month</h2>
            <div className="helper-table">
              <table>
                <thead>
                  <tr>
                    <th>Month</th>
                    <th data-right>Money in</th>
                    <th data-right>Money out</th>
                  </tr>
                </thead>
                <tbody>
                  {months.map(([m, a, b]) => (
                    <tr key={m} translate="no">
                      <td translate="no">{m.split('-').reverse().join('.')}</td>
                      <td translate="no" data-right>{amount(a)}</td>
                      <td translate="no" data-right>{amount(b)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

/* ---- letters ---------------------------------------------------------------------------------------- */
function Letters({ job, view, send, busy }) {
  const { heads, rows, use, skip, names, empty } = view
  return (
    <div className="check" data-pages={job.slides > 0 || job.preview === 'working' || undefined}>
      <div>
        <h2>{view.mode === 'places' ? 'Places in the letter' : 'What changes from letter to letter'}</h2>
        <ul className="helper-use">
          {Object.entries(use).map(([field, c]) => (
            <li key={field} data-why={c < 0 || undefined}>
              <span translate="no">{field}</span>
              <select value={c} disabled={busy} aria-label={`Column for ${field}`} onChange={(e) => send({ do: 'use', field, column: Number(e.target.value) })}>
                <option value={-1}>Leave as it is</option>
                {heads.map((h, i) => (
                  <option key={i} value={i} translate="no">
                    {h}
                  </option>
                ))}
              </select>
            </li>
          ))}
        </ul>
        {view.missing.length > 0 && (
          <p className="notice" data-tone="warn">
            <Alert width={16} height={16} />
            <span>
              Your table has no column for these places: <span translate="no">{view.missing.join(', ')}</span>
            </span>
          </p>
        )}
        {empty.length > 0 && (
          <p className="notice" data-tone="warn">
            <Alert width={16} height={16} />
            <span>
              These values are empty in the table: <span translate="no">{empty.slice(0, 6).map(([who, what]) => `${who} (${what})`).join(', ')}</span>
            </span>
          </p>
        )}
        <h2>Who gets a letter</h2>
        <ul className="helper-rows">
          {rows.slice(0, 200).map((r, i) => (
            <li key={i}>
              <label>
                <Tick on={!skip.includes(i)} busy={busy} onChange={() => send({ do: 'skip', row: i })} />
                <span translate="no">{names[i]}</span>
                <small translate="no">{r.filter((v) => v && v !== names[i]).slice(0, 4).join(', ')}</small>
              </label>
            </li>
          ))}
        </ul>
        {rows.length > 200 && <p className="note">{rows.length - 200} more rows are in the file.</p>}
      </div>
      <PagePanel job={job} found={NONE} />
    </div>
  )
}

/* ---- corrected and translated files ------------------------------------------------------------------- */
/** Spaces are shown as signs, otherwise nobody sees what changed. */
const seen = (text) => (text.trim() ? text : text.replace(/[^\n\t]/g, '\u2423'))

/** The sentence with its changes. A click on one of them uses it or leaves it. */
function Marked({ item, busy, onClick }) {
  const out = []
  let last = 0
  item.changes.forEach((c, k) => {
    out.push(<span key={`t${k}`} translate="no">{item.old.slice(last, c.a)}</span>)
    out.push(
      <button key={k} type="button" className="change" data-off={c.off || undefined} disabled={busy} aria-pressed={!c.off} title={c.why || (c.off ? 'Not used' : 'Used')} onClick={() => onClick(k)}>
        {c.b > c.a && <del translate="no">{seen(item.old.slice(c.a, c.b))}</del>}
        {c.to && <ins translate="no">{seen(c.to)}</ins>}
      </button>,
    )
    last = c.b
  })
  return (
    <p>
      {out}
      <span translate="no">{item.old.slice(last)}</span>
    </p>
  )
}

function Change({ item, send, busy, on, onPick }) {
  const [draft, setDraft] = useState(null)
  const why = [...new Set(item.changes.map((c) => c.why).filter(Boolean))]
  return (
    <li data-off={item.off || undefined} data-on={on || undefined}>
      <label className="helper-tick" title={item.off ? 'Not used' : 'Used'}>
        <Tick on={!item.off} busy={busy} onChange={() => send({ do: 'off', n: item.n })} label="Use this change" />
      </label>
      <div>
        {draft !== null ? (
          <form
            onSubmit={(e) => {
              e.preventDefault()
              if (draft.trim() && draft.trim() !== item.new) send({ do: 'text', n: item.n, text: draft })
              setDraft(null)
            }}
          >
            <textarea autoFocus value={draft} rows={Math.min(8, 1 + Math.ceil(draft.length / 60))} onChange={(e) => setDraft(e.target.value)} aria-label="Your own words" />
            <div className="row">
              <button type="submit" className="btn primary">
                Use
              </button>
              <button type="button" className="btn ghost" onClick={() => setDraft(null)}>
                Cancel
              </button>
            </div>
          </form>
        ) : item.changes.length ? (
          <Marked item={item} busy={busy} onClick={(k) => (onPick(item.n), send({ do: 'off', n: item.n, column: k }))} />
        ) : (
          <>
            <p translate="no">{item.new}</p>
            <small translate="no">{item.old}</small>
          </>
        )}
        {why.map((w) => (
          <small key={w} className="change-why">
            {w}
          </small>
        ))}
        {item.odd && item.odd.length > 0 && (
          <small className="part-strange">
            Not in the dictionary: <span translate="no">{item.odd.join(', ')}</span>
          </small>
        )}
        {draft === null && (
          <span className="row">
            {item.leaf > 0 && (
              <button type="button" className="link" onClick={() => onPick(item.n)}>
                {`Show on page ${item.leaf}`}
              </button>
            )}
            {!item.tabs && (
              <button type="button" className="link" disabled={busy} onClick={() => setDraft(item.new)}>
                Change the words
              </button>
            )}
            {item.kind !== 'mark' && !item.hand && (item.changes.length === 1 || item.changes.some((c) => c.off)) && (
              <button type="button" className="link" disabled={busy} title="Also not in other files. It can be allowed again where you choose the file." onClick={() => send({ do: 'never', n: item.n })}>
                Never suggest this again
              </button>
            )}
          </span>
        )}
      </div>
    </li>
  )
}

function Language({ job, view, send, busy }) {
  const [shown, setShown] = useState(60)
  const { items, left, task } = view
  const [onlyOdd, setOnlyOdd] = useState(false)
  const strange = items.filter((x) => x.odd && x.odd.length > 0)
  const [at, setAt] = useState(null)
  const found = useMemo(() => items.filter((x) => x.leaf).map((x) => ({ id: x.n, own: true, title: x.new, page: x.leaf, box: x.box, level: 'look' })), [items])
  const now = found.find((f) => f.id === at) || null
  const kinds = { ask: items.filter((x) => x.kind === 'ask'), word: onlyOdd && strange.length ? strange : items.filter((x) => x.kind === 'word'), mark: items.filter((x) => x.kind === 'mark') }
  const list = (some) => (
    <ul className="helper-changes">
      {some.map((x) => (
        <Change key={x.n} item={x} send={send} busy={busy} on={x.n === at} onPick={setAt} />
      ))}
    </ul>
  )
  return (
    <div className="check" data-pages={job.slides > 0 || job.preview === 'working' || undefined}>
      <div>
        {items.length === 0 && <p className="check-none">{task !== 'proof' ? 'Nothing was translated.' : view.alone ? 'All words are in the dictionary.' : 'The AI found no mistakes.'}</p>}
        {view.alone && <p className="note">Without AI only words were looked up in a dictionary. Commas and endings were not checked.</p>}
        {items.length > 0 && (
          <div className="helper-all">
            <button type="button" className="link" disabled={busy} onClick={() => send({ do: 'all', off: false })}>
              {kinds.ask.length ? 'Use all but the doubtful ones' : 'Use all'}
            </button>
            <button type="button" className="link" disabled={busy} onClick={() => send({ do: 'all', off: true })}>
              Use none
            </button>
            {strange.length > 0 && (
              <button type="button" className="link" aria-pressed={onlyOdd} onClick={() => setOnlyOdd(!onlyOdd)}>
                {onlyOdd ? 'Show all texts' : `Only texts with unknown words: ${strange.length}`}
              </button>
            )}
          </div>
        )}
        {kinds.word.length > 0 && (
          <>
            {task === 'proof' && <h2>Corrected words</h2>}
            {list(kinds.word.slice(0, shown))}
          </>
        )}
        {kinds.word.length > shown && (
          <button type="button" className="btn ghost" onClick={() => setShown(shown + 200)}>
            Show more
          </button>
        )}
        {kinds.ask.length > 0 && (
          <>
            <h2>Doubtful</h2>
            <p className="note">These may be right as they were, so the marked words are not changed. Click one to use it.</p>
            {list(kinds.ask)}
          </>
        )}
        {kinds.mark.length > 0 && (
          <details className="helper-left">
            <summary>{`Only spaces and punctuation: ${kinds.mark.length}`}</summary>
            {list(kinds.mark)}
          </details>
        )}
        {view.odd && view.odd.length > 0 && (
          <details className="helper-left" open={items.length === 0 || undefined}>
            <summary>{`Not in the dictionary: ${view.odd.length}`}</summary>
            <p className="note">Rare words and names can be right. Look at them yourself.</p>
            <p translate="no">{view.odd.join(', ')}</p>
          </details>
        )}
        {view.more > 0 && <p className="note">{view.more} more changes are in the file.</p>}
        {left.length > 0 && (
          <details className="helper-left">
            <summary>{left.length === 1 ? '1 text stayed as it was' : `${left.length} texts stayed as they were`}</summary>
            <p className="note">The AI changed a number in them or gave no useful answer. Look at them yourself.</p>
            <ul>
              {left.slice(0, 60).map((t, i) => (
                <li key={i} translate="no">
                  {t}
                </li>
              ))}
            </ul>
          </details>
        )}
        <p className="note">{task === 'proof' ? 'In Word every change can be accepted or rejected under Review. The AI can miss mistakes, and sometimes corrects what was right.' : 'Every number was compared with the original. The words were not, so let somebody read it who knows the language.'}</p>
      </div>
      <PagePanel job={job} found={found.filter((f) => f.id === at)} now={now} onPick={() => {}} />
    </div>
  )
}

/* ---- a new file ------------------------------------------------------------------------------------------ */
const typed = (b) => (b.kind === 'table' ? b.rows.map((r) => r.join(' | ')).join('\n') : b.items ? b.items.join('\n') : b.text)

function Part({ b, n, busy, send, strange = [], turned = [], odd = [] }) {
  const [draft, setDraft] = useState(null)
  if (draft !== null)
    return (
      <form
        className="part-form"
        onSubmit={(e) => {
          e.preventDefault()
          if (draft !== typed(b)) send(draft.trim() ? { do: 'text', n, text: draft } : { do: 'drop', n })
          setDraft(null)
        }}
      >
        <textarea autoFocus value={draft} rows={Math.min(16, 1 + draft.split('\n').reduce((s, x) => s + 1 + Math.floor(x.length / 70), 0))} onChange={(e) => setDraft(e.target.value)} aria-label="Your own words" />
        {b.kind !== 'title' && <small>{b.kind === 'table' ? 'One line for each row, with a vertical bar between the cells.' : b.items ? 'One line for each point.' : 'Leave it empty to remove this part.'}</small>}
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
  const List = b.kind === 'steps' ? 'ol' : 'ul'
  return (
    <div className="part">
      <div translate="no">
        {b.kind === 'title' && <h2 translate="no">{b.text}</h2>}
        {b.kind === 'heading' && <h3 translate="no">{b.text}</h3>}
        {b.kind === 'text' && <p translate="no">{b.text}</p>}
        {b.items && (
          <List>
            {b.items.map((x, i) => (
              <li key={i} translate="no">
                {x}
              </li>
            ))}
          </List>
        )}
        {b.kind === 'table' && (
          <div className="helper-table">
            <table>
              <tbody>
                {b.rows.map((r, i) => (
                  <tr key={i}>{r.map((c, k) => (i ? <td key={k} translate="no">{c}</td> : <th key={k} translate="no">{c}</th>))}</tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {turned.length > 0 && (
          <p className="part-strange">
            The numbers of your file say the opposite: <span translate="no">{turned.join(' ')}</span>
          </p>
        )}
        {strange.length > 0 && (
          <p className="part-strange">
            Not in your file: <span translate="no">{strange.join('; ')}</span>
          </p>
        )}
        {odd.length > 0 && (
          <p className="part-strange">
            Not in the dictionary: <span translate="no">{odd.join(', ')}</span>
          </p>
        )}
      </div>
      <button type="button" className="link" disabled={busy} onClick={() => setDraft(typed(b))}>
        Edit
      </button>
    </div>
  )
}

function Write({ job, view, send, busy }) {
  const [wish, setWish] = useState('')
  const { helping, blocks, wishes, output } = view
  const working = helping && helping.status === 'working'
  const ask = () => {
    if (!wish.trim() || busy) return
    send({ do: 'change', text: wish })
    setWish('')
  }
  return (
    <div className="check helper-write" data-pages>
      <div>
        <p className="notice" data-tone="warn">
          <Alert width={16} height={16} />
          {view.source ? (
            <span>
              The numbers were compared with <b translate="no">{view.source}</b>. The words were not, so read it before you use it.
            </span>
          ) : (
            <span>The AI wrote this from what it knows. Klade cannot check it, so read it before you use it.</span>
          )}
        </p>
        <div className="field">
          <span className="label">Make it</span>
          <Choice name="Make it" options={OUTPUTS} value={output} disabled={busy} onChange={(kind) => send({ do: 'output', kind })} />
        </div>
        <form
          className="talk-form"
          onSubmit={(e) => {
            e.preventDefault()
            ask()
          }}
        >
          <textarea value={wish} rows={2} maxLength={2000} onChange={(e) => setWish(e.target.value)} onKeyDown={onEnter(ask)} placeholder="What should be different? For example: for 12 people, shorter, add a shopping list" aria-label="What should be different?" />
          {working ? (
            <button type="button" className="btn ghost" onClick={() => api.stopChat(job.id).catch(() => {})}>
              Stop
            </button>
          ) : (
            <button type="submit" className="btn primary" disabled={!wish.trim() || busy}>
              Change
            </button>
          )}
        </form>
        {working && (
          <p className="note" aria-live="polite">
            <span translate="no">{helping.text}</span>: <span>{helping.message}</span>
          </p>
        )}
        {wishes.length > 0 && (
          <p className="note">
            Changed so far: <span translate="no">{wishes.join('; ')}</span>
          </p>
        )}
        <div className="parts">
          <Part key={`${job.version}-title`} b={{ kind: 'title', text: view.title }} busy={busy} send={(a) => a.do === 'text' && send({ do: 'title', text: a.text })} />
          {blocks.map((b, i) => (
            <Part key={`${job.version}-${i}`} b={b} n={i} busy={busy} send={send} strange={view.strange ? view.strange[i] : []} turned={(view.turned && view.turned[i]) || []} odd={view.odd ? view.odd[i] : []} />
          ))}
        </div>
      </div>
      <div>{output === 'xlsx' ? <Workbook job={job} /> : <PagePanel job={job} found={NONE} />}</div>
    </div>
  )
}

/* ---- paid or not ------------------------------------------------------------------------------------------- */
const STATES = { paid: 'Paid', part: 'Paid in part', open: 'Not paid', late: 'Overdue', more: 'Paid too much' }

function Paid({ view, send, busy }) {
  const [only, setOnly] = useState('')
  const { rows, payments, count } = view
  const free = payments.map((p, i) => ({ ...p, i })).filter((p) => !p.used)
  const said = (p) => `${date(p.date)}  ${amount(p.amount)}  ${p.party || p.details}`.slice(0, 80)
  const shown = rows.map((r, i) => ({ ...r, i })).filter((r) => !only || r.status === only)
  return (
    <div>
      <div className="helper-tabs">
        <Choice name="Show" options={[['', `All ${rows.length}`], ...Object.keys(STATES).filter((k) => count[k]).map((k) => [k, `${STATES[k]}: ${count[k]}`])]} value={only} onChange={setOnly} />
      </div>
      <div className="helper-table">
        <table>
          <thead>
            <tr>
              <th>Company</th>
              <th>Invoice</th>
              <th>Due</th>
              <th data-right>Total</th>
              <th data-right>Paid</th>
              <th>State</th>
              <th>Payment</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.i}>
                <td translate="no">{r.supplier || r.file}</td>
                <td translate="no">{r.number}</td>
                <td translate="no">{date(r.due)}</td>
                <td data-right translate="no">
                  {amount(r.total)}
                </td>
                <td data-right translate="no">
                  {r.got ? amount(r.got) : ''}
                </td>
                <td>
                  <span className="state" data-state={r.status}>
                    {STATES[r.status]}
                  </span>
                </td>
                <td data-why={r.how === 'amount' || undefined}>
                  {r.by.map((k) => (
                    <div key={k} translate="no">
                      {said(payments[k])}
                    </div>
                  ))}
                  {r.how === 'amount' && <small>Only the amount fits. Is this the right payment?</small>}
                  {(r.status === 'open' || r.status === 'late' || r.status === 'part') && free.length > 0 && (
                    <select value="" disabled={busy} aria-label="Payment for this invoice" onChange={(e) => send({ do: 'link', row: r.i, n: Number(e.target.value) })}>
                      <option value="" disabled>
                        Choose a payment
                      </option>
                      {free.map((p) => (
                        <option key={p.i} value={p.i} translate="no">
                          {said(p)}
                        </option>
                      ))}
                    </select>
                  )}
                </td>
                <td>
                  {r.by.length > 0 && (
                    <button type="button" className="icon-btn" disabled={busy} onClick={() => send({ do: 'unlink', row: r.i })} aria-label="Not this payment" title="Not this payment">
                      <Close width={15} height={15} />
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="note">
        Taken as bank statement: <span translate="no">{view.statements.join(', ')}</span>
      </p>
      <p className="note">{`Overdue means: not paid by ${date(view.last)}, the last day of the statement.`}</p>
    </div>
  )
}

/* ---- dates and deadlines ------------------------------------------------------------------------------------- */
const REMIND = [
  [0, 'On the day'],
  [1, '1 day'],
  [7, '1 week'],
  [14, '2 weeks'],
  [30, '1 month'],
]

function Dates({ job, view, send, busy }) {
  const [at, setAt] = useState(() => (view.rows.find((r) => !r.off) || view.rows[0]).n)
  const [old, setOld] = useState(false)
  const found = view.rows.map((r) => ({ id: r.n, own: true, title: r.text, page: r.place.leaf, box: r.place.box, level: 'look' }))
  const now = found.find((f) => f.id === at) || null
  const shown = view.rows.filter((r) => old || !r.off || r.deadline)
  return (
    <div className="check" data-pages={view.pages || undefined}>
      <div>
        <div className="field">
          <span className="label">Remind me before the date</span>
          <Choice name="Remind me before the date" options={REMIND} value={view.before} disabled={busy} onChange={(column) => send({ do: 'before', column })} />
        </div>
        <ul className="helper-changes date-list">
          {shown.map((r) => (
            <li key={r.n} data-off={r.off || undefined} data-on={r.n === at || undefined}>
              <label className="helper-tick">
                <Tick on={!r.off} busy={busy} onChange={() => send({ do: 'off', n: r.n })} label="Into the calendar" />
              </label>
              <div>
                <Line value={r.name} busy={busy} label="What" onSave={(text) => send({ do: 'text', n: r.n, text })} strong />
                <span className="date-day">{r.monthly ? <span>{`Every month, day ${r.monthly}`}</span> : <Line value={date(r.date)} busy={busy} label="Date" onSave={(text) => send({ do: 'date', n: r.n, text })} />}</span>
                <button type="button" className="talk-place" aria-pressed={r.n === at} onClick={() => setAt(r.n)}>
                  <q translate="no">{r.text}</q>
                  <small>
                    {view.names.length > 1 && <span translate="no">{r.place.file} </span>}
                    {r.place.page ? <span>{`page ${r.place.page}`}</span> : r.heading ? <span translate="no">{r.heading}</span> : null}
                  </small>
                </button>
              </div>
            </li>
          ))}
        </ul>
        {!old && shown.length < view.rows.length && (
          <button type="button" className="btn ghost" onClick={() => setOld(true)}>
            {view.rows.length - shown.length === 1 ? 'Show 1 more date, from the past or without a task' : `Show ${view.rows.length - shown.length} more dates, from the past or without a task`}
          </button>
        )}
        <p className="note">Open puts them into Outlook or another calendar on this computer. For a calendar on the phone, download the file and import it there.</p>
      </div>
      {view.pages && <PagePanel job={job} found={found.filter((f) => f.id === at)} now={now} count={view.leaves} onPick={() => {}} />}
    </div>
  )
}

/** A text that becomes a field when it is clicked. */
export function Line({ value, busy, label, onSave, strong }) {
  const [draft, setDraft] = useState(null)
  const done = () => {
    if (draft !== null && draft.trim() && draft.trim() !== value) onSave(draft.trim())
    setDraft(null)
  }
  if (draft === null)
    return (
      <button type="button" className="line-text" data-strong={strong || undefined} translate="no" disabled={busy} onClick={() => setDraft(value)} aria-label={`${label}: ${value}`} title={value}>
        {value}
      </button>
    )
  return (
    <input
      className="line-field"
      autoFocus
      value={draft}
      aria-label={label}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={done}
      onKeyDown={(e) => {
        if (e.key === 'Enter') done()
        if (e.key === 'Escape') setDraft(null)
      }}
    />
  )
}

/* ---- hidden data ----------------------------------------------------------------------------------------------- */
const PRIVATE = { own: 'Added by you', person: 'People', company: 'Companies', code: 'Codes and numbers', account: 'Accounts and cards', contact: 'Phone and mail', address: 'Addresses' }

function Hide({ job, view, send, busy }) {
  const [text, setText] = useState('')
  const [at, setAt] = useState([null, 0]) // which find, and which of its places
  const chosen = view.items.find((o) => o.n === at[0])
  const found = useMemo(() => ((chosen && chosen.places) || []).map(([page, box], id) => ({ id, own: true, title: chosen.text, page, box, level: 'look' })), [chosen])
  const now = found[at[1] % Math.max(1, found.length)] || null
  const groups = Object.keys(PRIVATE).filter((k) => view.items.some((o) => o.kind === k))
  const add = () => {
    if (!text.trim() || busy) return
    send({ do: 'add', text })
    setText('')
  }
  return (
    <div className="check" data-pages>
      <div>
        {view.kind !== 'pdf' && (
          <div className="field">
            <span className="label">Write instead</span>
            <Choice name="Write instead" options={[['labels', 'Person 1, Company 1'], ['bars', 'Black bars']]} value={view.style} disabled={busy} onChange={(kind) => send({ do: 'style', kind })} />
          </div>
        )}
        <form
          className="talk-form"
          onSubmit={(e) => {
            e.preventDefault()
            add()
          }}
        >
          <input value={text} maxLength={120} onChange={(e) => setText(e.target.value)} placeholder="Hide something else, for example a project name" aria-label="Hide something else" />
          <button type="submit" className="btn primary" disabled={!text.trim() || busy}>
            Hide
          </button>
        </form>
        {view.extra.text && (
          <div className="hide-copy">
            <CopyText url={api.downloadUrl(job.id, 'text')} />
            <span>For a chat with an AI. Put its answer into “Names back” afterwards.</span>
          </div>
        )}
        {groups.length === 0 && <p className="check-none">Nothing private was found by its form. Add what should be hidden.</p>}
        {groups.map((k) => {
          const own = view.items.filter((o) => o.kind === k)
          return (
            <section key={k} className="hide-group">
              <h2>
                {PRIVATE[k]}
                {own.length > 1 && (
                  <button type="button" className="link" disabled={busy} onClick={() => send({ do: 'group', kind: k })}>
                    {own.every((o) => o.off) ? 'Hide all' : 'Keep all'}
                  </button>
                )}
              </h2>
              <ul className="helper-rows">
                {own.map((o) => (
                  <li key={o.n} className="hide-row" data-on={o.n === at[0] || undefined}>
                    <Tick on={!o.off} busy={busy} onChange={() => send({ do: 'off', n: o.n })} label="Hide" />
                    <button type="button" aria-pressed={o.n === at[0]} disabled={!o.places || !o.places.length} title={o.places && o.places.length ? 'Show it on the page' : undefined} onClick={() => setAt(([n, k]) => [o.n, n === o.n ? k + 1 : 0])}>
                      <span>
                        <span translate="no">{o.text}</span>
                        {o.label && view.style === 'labels' && view.kind !== 'pdf' && <i translate="no">{o.label}</i>}
                        {o.count > 1 && <em>{` ${o.count} times`}</em>}
                      </span>
                      <small translate="no">…{o.around}…</small>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )
        })}
        <p className="note">{view.left.length ? 'Some of it is still in the file, see above.' : 'The finished file was searched once more, and nothing of this is left in it, also not in headers and properties.'}</p>
        <p className="note">{view.ai ? 'The AI looked for names. It can miss one, so read the file before you share it.' : 'Without AI only names beside words like director or accountant are found. Read the file before you share it.'}</p>
      </div>
      {view.kind === 'txt' ? (
        <blockquote className="helper-text helper-whole" translate="no">
          {view.text}
        </blockquote>
      ) : (
        <PagePanel job={job} found={found} now={now} onPick={() => {}} />
      )}
    </div>
  )
}

/** The whole text into the clipboard, also when it is longer than what is shown. */
function CopyText({ url, text, onDone }) {
  const [state, setState] = useState('')
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text !== undefined ? text : await (await fetch(url)).text())
      setState('Copied')
      setTimeout(() => setState(''), 2500)
      if (onDone) onDone()
    } catch {
      setState('Could not copy')
    }
  }
  return (
    <button type="button" className="btn ghost" onClick={copy}>
      <Copy width={16} height={16} /> <span>{state || 'Copy the text'}</span>
    </button>
  )
}

/* ---- hidden names back in their places --------------------------------------------------------------------------- */
function Back({ job, view, send, busy }) {
  return (
    <div className="check" data-pages>
      <div>
        {view.choices.length > 1 && (
          <label className="field">
            <span className="label">The names are from</span>
            <select value={view.key} disabled={busy} onChange={(e) => send({ do: 'key', key: e.target.value })}>
              {view.choices.map(([key, title], i) => (
                <option key={key} value={key} translate="no">
                  {view.choices.filter(([, t]) => t === title).length > 1 ? `${title} (${i + 1})` : title}
                </option>
              ))}
            </select>
          </label>
        )}
        {view.choices.length === 1 && (
          <p className="note">
            The names are from <span translate="no">{view.choices[0][1]}</span>
          </p>
        )}
        <div className="helper-table">
          <table>
            <thead>
              <tr>
                <th>Place</th>
                <th>Name</th>
                <th data-right>Number</th>
              </tr>
            </thead>
            <tbody>
              {view.rows.map((r) => (
                <tr key={r.label || `bar ${r.name}`}>
                  <td translate={r.label ? 'no' : undefined}>{r.label ? `[${r.label}]` : 'Black bar'}</td>
                  <td translate={r.name ? 'no' : undefined}>{r.name || 'Not known'}</td>
                  <td data-right translate="no">
                    {r.count}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {view.open && view.open.length > 0 && (
          <div className="helper-open">
            <h2>Still black</h2>
            <ul>
              {view.open.map((x, i) => (
                <li key={i} translate="no">
                  …{x}…
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="note">{view.rows.some((r) => r.label) ? 'Where the sentence is as before, a name comes back as it was. In new sentences check the endings of the words.' : 'The bars were matched by the words around them. Look through the file once.'}</p>
      </div>
      {view.text ? (
        <div>
          <CopyText url={api.downloadUrl(job.id)} />
          <blockquote className="helper-text helper-whole" translate="no">
            {view.text}
          </blockquote>
        </div>
      ) : (
        <PagePanel job={job} found={NONE} />
      )}
    </div>
  )
}

/* ---- next year's report -------------------------------------------------------------------------------------------- */
function Next({ job, view, send, busy }) {
  const [all, setAll] = useState(false)
  const { texts, tables, year } = view
  const gaps = texts.filter((t) => t.had > 0)
  const look = texts.filter((t) => t.look)
  const rest = texts.filter((t) => !t.had && !t.look)
  const moved = tables.filter((t) => t.how)
  const [at, setAt] = useState('')
  const found = useMemo(() => [...texts.map((t) => ['s', t]), ...tables.map((t) => ['t', t])].filter(([, t]) => t.leaf).map(([k, t]) => ({ id: k + t.n, own: true, title: t.new || t.name, page: t.leaf, box: t.box, level: 'look' })), [texts, tables])
  const now = found.find((f) => f.id === at) || null
  const row = (t) => (
    <li key={t.n} data-off={t.off || undefined}>
      <label className="helper-tick" title={t.off ? 'Not used' : 'Used'}>
        <Tick on={!t.off} busy={busy} onChange={() => send({ do: 'off', n: t.n })} label="Use this change" />
      </label>
      <Sentence t={t} busy={busy} send={send} onPick={() => setAt(`s${t.n}`)} />
    </li>
  )
  return (
    <div className="check" data-pages={job.slides > 0 || job.preview === 'working' || undefined}>
      <div>
        <div className="field next-year">
          <span className="label">The report is about</span>
          <select value={year} disabled={busy} aria-label="Year of this report" onChange={(e) => send({ do: 'year', n: Number(e.target.value) })}>
            {[year - 1, year, year + 1].map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </select>
        </div>
        {gaps.length > 0 && (
          <>
            <h2>{`Sentences with an amount of ${year}`}</h2>
            <p className="note">The amount is taken out and marked yellow in the file. Write the new one when you have it.</p>
            <ul className="helper-changes">{gaps.map(row)}</ul>
          </>
        )}
        {look.length > 0 && (
          <>
            <h2>Dates that did not move</h2>
            <p className="note">Single days, like the end of a contract. Look whether they are still right.</p>
            <ul className="helper-changes">
              {look.map((t) => (
                <li key={t.n} className="helper-plain">
                  <Sentence t={t} busy={busy} send={send} onPick={() => setAt(`s${t.n}`)} />
                </li>
              ))}
            </ul>
          </>
        )}
        <h2>Tables</h2>
        <p className="note">{`The amounts of ${year} are now last year’s. ${view.empty} places wait for new ones.`}</p>
        {view.given > 0 && <p className="note">{`${view.filled} amounts came from your Excel file.`}</p>}
        <ul className="helper-rows">
          {moved.map((t) => (
            <li key={t.n} className="hide-row" data-on={at === `t${t.n}` || undefined}>
              <Tick on={!t.off} busy={busy} onChange={() => send({ do: 'table', n: t.n })} label="Move the years in this table" />
              <button type="button" aria-pressed={at === `t${t.n}`} disabled={!t.leaf} title={t.leaf ? 'Show it on the page' : undefined} onClick={() => setAt(`t${t.n}`)}>
                <span translate="no">{t.name}</span>
                <small>{t.filled > 0 ? `${t.filled} of ${t.cells} filled in` : t.cells === 1 ? '1 place empty' : `${t.cells} places empty`}</small>
              </button>
            </li>
          ))}
        </ul>
        {rest.length > 0 && (
          <>
            <h2>Other sentences with a year</h2>
            <ul className="helper-changes">{(all ? rest : rest.slice(0, 8)).map(row)}</ul>
            {!all && rest.length > 8 && (
              <button type="button" className="btn ghost" onClick={() => setAll(true)}>
                {`Show all ${rest.length}`}
              </button>
            )}
          </>
        )}
        <p className="note">When the new amounts are in, let Klade check the report for mistakes.</p>
      </div>
      <PagePanel job={job} found={found.filter((f) => f.id === at)} now={now} onPick={() => {}} />
    </div>
  )
}

function Sentence({ t, busy, send, onPick }) {
  const [draft, setDraft] = useState(null)
  if (draft !== null)
    return (
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (draft.trim() && draft.trim() !== t.new) send({ do: 'text', n: t.n, text: draft })
          setDraft(null)
        }}
      >
        <textarea autoFocus value={draft} rows={Math.min(8, 1 + Math.ceil(draft.length / 60))} onChange={(e) => setDraft(e.target.value)} aria-label="Your own words" />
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
    <div>
      <p translate="no">
        {t.parts.length ? t.parts.map(([kind, text], i) => (kind === '-' ? <del key={i} translate="no">{text}</del> : kind === '+' ? <ins key={i} translate="no">{text}</ins> : <span key={i} translate="no">{text}</span>)) : t.new}
      </p>
      <span className="row">
        {t.leaf > 0 && (
          <button type="button" className="link" onClick={onPick}>
            {`Show on page ${t.leaf}`}
          </button>
        )}
        {!t.tabs && (
          <button type="button" className="link" disabled={busy} onClick={() => setDraft(t.new)}>
            Change the words
          </button>
        )}
        {t.had > 0 && !t.hand && (
          <button type="button" className="link" disabled={busy} onClick={() => send({ do: 'keep', n: t.n })}>
            {t.gaps.length ? 'Keep the amount' : 'Take the amount out'}
          </button>
        )}
      </span>
    </div>
  )
}

/* ---- all of them ------------------------------------------------------------------------------------------- */
function summary(mode, v) {
  if (mode === 'ask') return v.talk.length === 0 ? 'Ready for your questions' : v.talk.length === 1 ? '1 question' : `${v.talk.length} questions`
  if (mode === 'invoices') return `${v.rows.length === 1 ? '1 invoice' : `${v.rows.length} invoices`}${v.look ? `, ${v.look} to look at` : ''}`
  if (mode === 'bank') return `${v.count === 1 ? '1 payment' : `${v.count} payments`}${v.open ? `, ${v.open} without a category` : ''}`
  if (mode === 'letters') return v.count === 1 ? '1 letter' : `${v.count} letters`
  if (mode === 'proof') return v.task === 'proof' ? `${v.used === 1 ? '1 correction' : `${v.used} corrections`}${v.ask ? `, ${v.ask} doubtful` : ''}` : v.used === 1 ? '1 text translated' : `${v.used} texts translated`
  if (mode === 'paid') return `${v.count.paid + v.count.more} of ${v.rows.length} paid`
  if (mode === 'dates') return v.used === 1 ? '1 date for the calendar' : `${v.used} dates for the calendar`
  if (mode === 'hide') return v.used === 1 ? '1 find hidden' : `${v.used} finds hidden`
  if (mode === 'back') return v.used === 1 ? '1 name is back' : `${v.used} names are back`
  if (mode === 'match') return v.count.other + v.count.a + v.count.b === 0 ? 'Both lists are the same' : `${v.count.other + v.count.a + v.count.b} to look at`
  if (mode === 'calc') return v.error || v.missing.length || v.count == null ? 'Not finished yet' : `${v.count === 1 ? '1 row calculated' : `${v.count} rows calculated`}${v.wrong ? `, ${v.wrong} to look at` : ''}`
  if (mode === 'pay') return v.wrong.length || v.lacking.length || !v.count ? 'Not finished yet' : `${v.count === 1 ? '1 payment' : `${v.count} payments`}${v.stopped ? `, ${v.stopped} not in the file` : v.look ? `, ${v.look} to look at` : ''}`
  if (mode === 'slips') return v.count === 0 ? 'Not finished yet' : v.count === 1 ? '1 payslip' : `${v.count} payslips`
  if (mode === 'balance') return v.count === 1 ? '1 statement' : `${v.count} statements`
  if (mode === 'partners') return v.count.bad + v.count.look ? `${v.count.bad + v.count.look} to look at` : v.count.open ? 'Not checked yet' : 'All in order'
  if (mode === 'bill') return v.missing.length ? 'Not finished yet' : 'Ready to send'
  if (mode === 'receipts') return `${v.rows.length === 1 ? '1 receipt' : `${v.rows.length} receipts`}${v.look ? `, ${v.look} to look at` : ''}`
  if (mode === 'accounts') return `${v.rows.length === 1 ? '1 document' : `${v.rows.length} documents`}${v.ask ? `, ${v.ask} to confirm` : ''}`
  if (mode === 'explain') return v.gaps ? v.gaps === 1 ? '1 place for you to write' : `${v.gaps} places for you to write` : 'Ready'
  if (mode === 'contract') return v.look ? `${v.look} to look at` : v.used === 1 ? '1 clause' : `${v.used} clauses`
  if (mode === 'form') return `${v.filled} of ${v.fields.filter((f) => f.kind !== 'tick').length} filled in`
  if (mode === 'names') return v.changed === 1 ? '1 new name' : `${v.changed} new names`
  if (mode === 'mail') return 'Draft of your answer'
  if (mode === 'word') return v.count === 1 ? 'Your Word file' : `${v.count} Word files`
  if (mode === 'swap') return !v.ready ? 'Not finished yet' : v.count === 1 ? '1 place changed' : `${v.count} places changed`
  if (mode === 'digest') return v.used === 1 ? '1 point' : `${v.used} points`
  if (mode === 'minutes') return v.gaps ? (v.gaps === 1 ? '1 place for you to write' : `${v.gaps} places for you to write`) : v.count === 1 ? '1 task' : `${v.count} tasks`
  if (mode === 'hours') return v.count === 0 ? 'Not finished yet' : v.count === 1 ? '1 employee' : `${v.count} employees`
  if (mode === 'join') return v.count === 1 ? '1 row' : `${v.count} rows`
  if (mode === 'stamp') return v.nothing ? 'Not finished yet' : v.owners.length === 1 ? '1 page' : `${v.owners.length} pages`
  if (mode === 'find') return !v.query ? 'Ready to search' : v.count === 0 ? 'Nothing found' : v.count === 1 ? 'Found in 1 file' : `Found in ${v.count} files`
  if (mode === 'next') return `Report for ${v.year + 1}`
  if (mode === 'pages') return v.pages.length === 1 ? '1 page' : `${v.pages.length} pages`
  return 'Your new file'
}

const VIEWS = { ask: Ask, letters: Letters, proof: Language, write: Write, dates: Dates, hide: Hide, back: Back, next: Next, pages: PageBoard, match: MatchView, calc: CalcView, pay: Pay, slips: Slips, balance: Balance, partners: Partners, bill: BillView, receipts: Receipts, accounts: Accounts, explain: Explain, contract: Contract, form: FormView, names: Names, mail: Mail, word: ToWord, swap: Swap, digest: Digest, minutes: Minutes, hours: Hours, join: Joined, stamp: Stamped, find: Found }

/** One helper from the first question to the finished file. */
export default function Helpers({ mode, files, onFiles, text, onText, pasting, onPasting, opts, onOpts, ready, onOpenSettings, onExample, starting, error, job, onStart, onJob, onReset, onCancel }) {
  const [busy, setBusy] = useState(false)
  const [wrong, setWrong] = useState('')
  const [tab, setTab] = useState('list')
  const line = useRef(Promise.resolve())
  const h = HELPERS[mode]
  const view = job && job.status === 'done' ? job.helper : null
  const working = !!view && !!view.helping && view.helping.status === 'working'
  const failed = view && view.helping && view.helping.status === 'error' ? view.helping.error : ''
  const run = (call) => {
    setBusy(true)
    setWrong('')
    line.current = line.current
      .then(call)
      .then(onJob)
      .catch((e) => setWrong(e.message))
      .finally(() => setBusy(false))
  }
  // an invoice needs no file, so its form opens at once. A timesheet begins with the people of last month
  const form = mode === 'bill' || (mode === 'hours' && !files.length)
  const begun = useRef(false)
  useEffect(() => {
    if (!form || job || starting || begun.current) return
    begun.current = true
    onStart(opts)
  }, [])
  if (form && !job && error)
    return (
      <p className="notice" data-tone="error" role="alert">
        <Alert width={16} height={16} />
        <span>{error}</span>
      </p>
    )
  if (form && !job) return null
  if (!job && !starting)
    return <Setup mode={mode} files={files} onFiles={onFiles} text={text} onText={onText} pasting={pasting} onPasting={onPasting} opts={opts} onOpts={onOpts} ready={ready} onOpenSettings={onOpenSettings} onExample={onExample} starting={starting} error={error} onStart={onStart} />
  if (!view) return <RunView job={job} running={h.running} failure={h.failure} onReset={onReset} onCancel={onCancel} onRetry={() => onStart(opts)} />

  const send = (body) => run(() => api.help(job.id, body))
  const table = ['invoices', 'bank', 'paid', 'receipts', 'accounts'].includes(mode)
  const View = VIEWS[mode]
  const look = (mode === 'invoices' && view.look > 0) || (mode === 'calc' && (view.wrong > 0 || view.count == null)) || (mode === 'pay' && (view.wrong.length > 0 || view.stopped + view.look > 0 || !view.count)) || (mode === 'slips' && !view.count) || (mode === 'partners' && view.count.good < view.rows.length) || (mode === 'bank' && view.open > 0) || (mode === 'paid' && view.count.late > 0) || (mode === 'hide' && view.left.length > 0) || (mode === 'match' && view.count.other + view.count.a + view.count.b > 0) || (mode === 'bill' && (view.missing.length > 0 || view.doubts.length > 0)) || (['receipts', 'contract'].includes(mode) && view.look > 0) || (mode === 'accounts' && view.ask > 0) || (mode === 'explain' && view.gaps > 0) || (mode === 'form' && view.left > 0) || (mode === 'mail' && view.strange.length > 0) || (mode === 'swap' && !view.count) || (mode === 'minutes' && view.gaps > 0) || (mode === 'hours' && (!view.count || view.left.length > 0)) || (mode === 'join' && !view.count) || (mode === 'stamp' && (view.nothing || view.covers.length > 0)) || (mode === 'find' && view.query !== '' && !view.count) || (mode === 'word' && view.files.some((f) => f.why || f.lost.length > 0))
  const from = mode === 'write' || mode === 'bill' ? view.title : mode === 'find' ? view.folder : mode === 'hours' && !job.source ? `${view.month.slice(5)}.${view.month.slice(0, 4)}` : `${job.source}${job.others.length ? ` +${job.others.length}` : ''}`
  const extras = [view.extra.clean && ['clean', 'Without marks', view.extra.clean], view.extra.zip && ['zip', mode === 'pages' ? 'The parts' : 'One file each', view.extra.zip], view.extra.xlsx && ['xlsx', mode === 'swap' ? 'List of changes' : 'Excel', view.extra.xlsx], view.extra.word && ['word', 'Word', view.extra.word], view.extra.xml && ['xml', 'XML', view.extra.xml], view.extra.csv && ['csv', 'CSV', view.extra.csv], view.extra.pdf && ['pdf', 'PDF', view.extra.pdf], view.extra.ics && ['ics', 'Calendar', view.extra.ics]].filter(Boolean)
  return (
    <>
      <div className="slim check-top">
        <section className="slim-part" data-role="source" aria-label="File">
          <Page width={18} height={18} />
          <span className="slim-name" translate="no" title={from}>
            {from}
          </span>
          <button type="button" className="link" onClick={form ? () => onStart(opts) : onReset}>
            {mode === 'bill' ? 'New invoice' : 'Start over'}
          </button>
        </section>
        <section className="slim-part slim-style check-sum" data-role={look ? 'warn' : 'result'} aria-label="Result">
          {look ? <Alert width={18} height={18} /> : <Check width={18} height={18} />}
          <b>{summary(mode, view)}</b>
          <button type="button" className="icon-btn helper-undo" disabled={!job.undo || busy || working} onClick={() => run(() => api.undo(job.id))} aria-label="Undo" title="Undo (Ctrl + Z)">
            <Undo />
          </button>
        </section>
        {job.result && (
          <section className="slim-part slim-result" data-role="result" aria-label="File">
            <OpenResult key={`${job.id}-${job.version}`} job={job} short named={mode === 'find' ? 'Open the list' : ''} extras={extras} />
          </section>
        )}
      </div>
      {(wrong || failed) && (
        <p className="notice" data-tone="error" role="alert">
          <Alert width={16} height={16} />
          <span>{wrong || failed}</span>
        </p>
      )}
      {job.warnings.length > 0 && (
        <p className="notice" data-tone="warn">
          <Alert width={16} height={16} />
          <span>
            {job.warnings.map((w) => (
              <span key={w}>{w} </span>
            ))}
          </span>
        </p>
      )}
      {view.failed && view.failed.length > 0 && (
        <div className="notice" data-tone="warn">
          <Alert width={16} height={16} />
          <ul>
            {view.failed.map(([name, why]) => (
              <li key={name}>
                <b translate="no">{name}: </b>
                <span>{why}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {table && (
        <div className="helper-tabs">
          <Choice
            name="Show"
            options={[
              ['list', mode === 'bank' ? 'Categories' : mode === 'accounts' ? 'Accounts' : 'Look through'],
              ['book', 'Excel file'],
            ]}
            value={tab}
            onChange={setTab}
          />
        </div>
      )}
      {table && tab === 'book' ? <Workbook job={job} /> : mode === 'invoices' ? <Invoices view={view} send={send} busy={busy} /> : mode === 'bank' ? <Bank view={view} send={send} busy={busy} /> : mode === 'paid' ? <Paid view={view} send={send} busy={busy} /> : <View job={job} view={view} send={send} busy={busy || working} />}
    </>
  )
}
