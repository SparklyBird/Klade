import { useEffect, useId, useRef, useState } from 'react'
import { api } from './api.js'
import { ALL_EXTS, BOOK_EXTS, CONVERT_EXTS, PICTURE_EXTS, SOURCE_EXTS, bytes, deckAmong, extOf, isAllowed, writingIn } from './format.js'
import { Alert, Close, Page } from './Icons.jsx'
import { DropZone } from './Sheets.jsx'

const bar = (x, y, w, c = 'currentColor', h = 2) => <rect key={`${x}-${y}`} x={x} y={y} width={w} height={h} rx="1" fill={c} />

/** Small drawings of what comes out. */
export const ART = {
  summarize: (
    <>
      <rect width="64" height="40" fill="#0b2e3f" />
      <circle cx="64" cy="40" r="26" fill="#0f7c90" />
      <circle cx="64" cy="40" r="13" fill="#e8825a" />
      {bar(7, 15, 26, '#fff', 3)}
      {bar(7, 21, 18, '#9fc3cf')}
    </>
  ),
  excel: (
    <>
      <rect width="64" height="40" fill="#fff" />
      <rect width="64" height="9" fill="#1e6b45" />
      {[15, 21, 27].flatMap((y) => [bar(5, y, 18, '#83827d'), bar(32, y, 10, '#83827d'), bar(49, y, 10, '#83827d')])}
      <path d="M0 33h64" stroke="#1e6b45" />
      {[5, 32, 49].map((x) => bar(x, 35, x === 5 ? 12 : 10, '#123f29'))}
    </>
  ),
  pdf: (
    <>
      <rect width="64" height="40" fill="#dddcd8" />
      <path d="M18 3h22l7 7v30H18z" fill="#fff" />
      <path d="M40 3v7h7" fill="#c3c2bd" />
      {[15, 20, 25, 30].map((y, i) => bar(23, y, [18, 14, 18, 10][i], '#83827d'))}
    </>
  ),
  check: (
    <>
      <rect width="64" height="40" fill="#fff" />
      {[7, 14, 21, 28].map((y, i) => bar(6, y, [26, 20, 26, 15][i], '#83827d'))}
      <rect x="4" y="18.500" width="31" height="7" rx="1.500" fill="none" stroke="#c4372b" strokeWidth="1.500" />
      <path d="M35 22h6" stroke="#c4372b" strokeWidth="1.200" />
      <rect x="41" y="15" width="19" height="14" rx="1.500" fill="#fcecea" />
      {bar(44, 19, 12, '#c4372b')}
      {bar(44, 23.5, 8, '#c4372b')}
    </>
  ),
  compare: (
    <>
      <rect width="64" height="40" fill="#dddcd8" />
      <rect x="5" y="5" width="25" height="30" fill="#fff" />
      <rect x="34" y="5" width="25" height="30" fill="#fff" />
      <rect x="7" y="16.500" width="21" height="6" rx="1" fill="#f8dfbf" />
      <rect x="36" y="16.500" width="21" height="6" rx="1" fill="#f8dfbf" />
      {[11, 26].flatMap((y) => [bar(9, y, 16, '#83827d'), bar(38, y, 16, '#83827d')])}
      {bar(9, 18.5, 11, '#8a5a1f')}
      {bar(38, 18.5, 16, '#8a5a1f')}
    </>
  ),
  restyle: (
    <>
      <rect width="64" height="40" fill="#dddcd8" />
      <rect x="4" y="8" width="24" height="24" fill="#fff" />
      {[13, 18, 23].map((y) => bar(8, y, 15, '#83827d'))}
      <path d="M31 20h5m-2-2.500 2.500 2.500-2.500 2.500" stroke="#6a4bb0" strokeWidth="1.500" fill="none" />
      <rect x="39" y="8" width="21" height="24" fill="#6a4bb0" />
      {[13, 18, 23].map((y) => bar(42, y, 13, '#e6dffa'))}
    </>
  ),
}

ART.ask = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <path d="M6 6h36v13H16l-5 5v-5H6z" fill="#fff" />
    {bar(11, 11, 24, '#83827d', 3)}
    <path d="M58 18H27v13h22l5 5v-5h4z" fill="#2b5c8f" />
    {bar(31, 22, 22, '#fff')}
    {bar(31, 26, 14, '#b9cde2')}
  </>
)
ART.proof = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {[8, 32].map((y) => bar(6, y, 50, '#83827d'))}
    {bar(6, 16, 20, '#83827d')}
    {bar(29, 16, 14, '#c4372b')}
    <path d="M28 17h16" stroke="#c4372b" strokeWidth="1.500" />
    {bar(46, 16, 12, '#17785a', 3)}
    {bar(6, 24, 14, '#17785a', 3)}
    {bar(23, 24, 34, '#83827d')}
  </>
)
ART.invoices = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <path d="M4 5h17v24H4z" fill="#fff" stroke="#c3c2bd" />
    <path d="M9 10h17v24H9z" fill="#fff" stroke="#c3c2bd" />
    {[15, 20].map((y) => bar(12, y, 11, '#83827d'))}
    {bar(17, 28, 6, '#1e6b45', 2.5)}
    <path d="M29 21h4m-1.500-2 2 2-2 2" stroke="#1e6b45" strokeWidth="1.500" fill="none" />
    <rect x="37" y="8" width="24" height="25" fill="#fff" />
    <rect x="37" y="8" width="24" height="6" fill="#1e6b45" />
    {[18, 23, 28].flatMap((y) => [bar(40, y, 9, '#83827d'), bar(52, y, 6, '#83827d')])}
  </>
)
ART.bank = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {[
      [7, 40, '#2b5c8f'],
      [14, 27, '#c77700'],
      [21, 33, '#6a4bb0'],
      [28, 14, '#17785a'],
    ].flatMap(([y, w, c]) => [bar(5, y + 0.5, 10, '#83827d'), <rect key={c} x="19" y={y - 0.5} width={w} height="4" rx="1" fill={c} />])}
    <path d="M18.500 4v31" stroke="#c3c2bd" />
  </>
)
ART.letters = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    {[0, 1, 2].map((i) => (
      <g key={i} transform={`translate(${6 + i * 19} ${8 - i})`}>
        <rect width="15" height="25" fill="#fff" stroke="#c3c2bd" strokeWidth="0.500" />
        <rect x="2.500" y="4" width="8" height="2.500" rx="1" fill={['#2b5c8f', '#6a4bb0', '#17785a'][i]} />
        {[10, 14, 18].map((y) => (
          <rect key={y} x="2.500" y={y} width="10" height="1.500" rx="0.700" fill="#83827d" />
        ))}
      </g>
    ))}
  </>
)
ART.write = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {bar(6, 7, 24, '#2b5c8f', 4)}
    {[16, 21, 26].map((y, i) => bar(6, y, [34, 30, 18][i], '#83827d'))}
    <path d="M52 8l5 5-17 17-7 2 2-7z" fill="#e8b04a" />
    <path d="M35 25l5 5-7 2z" fill="#14202b" />
  </>
)

ART.pages = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    {[5, 24, 43].map((x, i) => (
      <g key={x}>
        <rect x={x} y={i === 1 ? 4 : 8} width="16" height="22" fill="#fff" stroke={i === 1 ? '#2b5c8f' : '#c3c2bd'} />
        {[0, 5, 10].map((y) => bar(x + 3, (i === 1 ? 9 : 13) + y, 10, '#83827d', 1.5))}
      </g>
    ))}
    <path d="M16 34h32m-3-2.500 3 2.500-3 2.500" stroke="#2b5c8f" strokeWidth="1.500" fill="none" />
  </>
)
ART.next = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {bar(5, 6, 12, '#83827d')}
    {bar(29, 5, 12, '#a3a29d', 4)}
    {bar(47, 5, 12, '#6a4bb0', 4)}
    {[14, 21, 28].flatMap((y) => [bar(5, y, 16, '#83827d'), bar(31, y, 10, '#83827d'), <rect key={y} x="47" y={y - 1.5} width="12" height="5" fill="none" stroke="#6a4bb0" strokeWidth="0.800" strokeDasharray="1.500 1" />])}
    <path d="M52 35H36m3-2.500L36 35l3 2.500" stroke="#6a4bb0" strokeWidth="1.200" fill="none" />
  </>
)
ART.hide = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {[8, 16, 24, 32].map((y) => bar(6, y, 52, '#bdbcb7'))}
    <rect x="14" y="6" width="19" height="6" rx="1" fill="#14202b" />
    <rect x="34" y="14" width="22" height="6" rx="1" fill="#14202b" />
    <rect x="6" y="30" width="16" height="6" rx="1" fill="#14202b" />
  </>
)
ART.back = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {[8, 16, 24, 32].map((y) => bar(6, y, 52, '#bdbcb7'))}
    <rect x="14" y="5" width="19" height="8" rx="1" fill="#d3ebe1" />
    {bar(17, 8, 13, '#17785a')}
    <rect x="34" y="21" width="22" height="8" rx="1" fill="#d3ebe1" />
    {bar(37, 24, 16, '#17785a')}
  </>
)
ART.paid = (
  <>
    <rect width="64" height="40" fill="#fff" />
    {[8, 18, 28].map((y, i) => (
      <g key={y}>
        {bar(6, y, 22, '#83827d')}
        {bar(36, y, 10, '#83827d')}
        {i === 1 ? <path d={`M53 ${y - 2}l5 5m0-5-5 5`} stroke="#c4372b" strokeWidth="1.800" /> : <path d={`M52 ${y + 0.5}l2.500 2.500 5-5`} stroke="#17785a" strokeWidth="1.800" fill="none" />}
      </g>
    ))}
  </>
)
ART.match = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <rect x="4" y="4" width="25" height="32" fill="#fff" />
    <rect x="35" y="4" width="25" height="32" fill="#fff" />
    <rect x="35" y="17" width="25" height="6" fill="#f8dfbf" />
    <rect x="4" y="17" width="25" height="6" fill="#f8dfbf" />
    {[9, 19, 29].map((y) => bar(7, y, 10, '#83827d'))}
    {[9, 19, 29].map((y) => bar(21, y, 5, '#83827d'))}
    {[9, 19].flatMap((y) => [bar(38, y, 10, '#83827d'), bar(52, y, 5, y === 19 ? '#c4372b' : '#83827d')])}
    <rect x="37" y="27.500" width="21" height="5" fill="none" stroke="#c4372b" strokeWidth="0.900" strokeDasharray="1.500 1" />
    <path d="M30 10h4M30 20h4" stroke="#17785a" strokeWidth="1.500" />
  </>
)
ART.bill = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <path d="M14 2h36v36H14z" fill="#fff" />
    {bar(18, 6, 15, '#14202b', 3)}
    {bar(41, 6, 6, '#83827d')}
    {[14, 19, 24].flatMap((y) => [bar(18, y, 15, '#a3a29d', 1.5), bar(41, y, 6, '#a3a29d', 1.5)])}
    <path d="M18 28.500h29" stroke="#14202b" strokeWidth="0.900" />
    {bar(34, 31, 13, '#17785a', 3)}
  </>
)
ART.dates = (
  <>
    <rect width="64" height="40" fill="#dddcd8" />
    <rect x="14" y="5" width="36" height="31" rx="1.500" fill="#fff" />
    <path d="M14 6.500a1.500 1.500 0 0 1 1.500-1.500h33a1.500 1.500 0 0 1 1.500 1.500V12H14z" fill="#c77700" />
    {[16, 22, 28].flatMap((y) => [18, 25, 32, 39].map((x) => <rect key={`${x}-${y}`} x={x} y={y} width="5" height="4" fill={x === 32 && y === 22 ? '#c77700' : '#dddcd8'} />))}
  </>
)

/** Everything Klade can do, by what it is for. many: name and hint when several files are there, without it the job takes one file.
    files: not from pasted text. from: hint when a file is there. */
const GROUPS = [
  {
    name: 'Turn it into',
    tone: 'source',
    jobs: [
      { id: 'summarize', name: 'Slides', text: 'A short presentation of the report. Uses AI.', exts: SOURCE_EXTS, many: ['One presentation', 'With the main points of all files. Uses AI.'] },
      { id: 'excel', name: 'Excel', text: 'All tables and text, with real numbers and totals.', exts: CONVERT_EXTS.filter((e) => !BOOK_EXTS.includes(e)), many: ['Excel', 'One workbook for each file.'] },
      { id: 'pdf', name: 'PDF', text: 'To send or print.', exts: CONVERT_EXTS, many: ['PDF', 'One for each file.'] },
      { id: 'restyle', name: 'Another look', text: 'The same content in the style of another file.', exts: SOURCE_EXTS },
      { id: 'pages', name: 'PDF pages', text: 'Join, split, turn and reorder pages.', exts: ['.pdf', ...PICTURE_EXTS], many: ['PDF pages', 'Join them into one PDF, in any order.'], files: true },
    ],
  },
  {
    name: 'Read and check',
    tone: 'attn',
    jobs: [
      { id: 'check', name: 'Check for mistakes', text: 'Totals, balance sheet, notes, years and page numbers.', exts: CONVERT_EXTS, many: ['Check for mistakes', 'Every file on its own.'] },
      { id: 'compare', name: 'Compare', text: 'With another file: last year’s report, or an earlier draft.', exts: CONVERT_EXTS, many: ['Compare', 'What changed from one file to the other.'] },
      { id: 'ask', name: 'Ask questions', text: 'Answers with the sentence and the page. Uses AI.', exts: SOURCE_EXTS, many: ['Ask questions', 'About all files together. Uses AI.'] },
      { id: 'dates', name: 'Dates and deadlines', text: 'From contracts and letters into your calendar.', exts: CONVERT_EXTS, many: ['Dates and deadlines', 'From all files into one calendar.'] },
      { id: 'match', name: 'Match two lists', text: 'What is missing in one of them, and which amounts differ.', exts: CONVERT_EXTS, many: ['Match two lists', 'Row by row, by number and amount.'], files: true, most: 2 },
    ],
  },
  {
    name: 'Write and change',
    tone: 'style',
    jobs: [
      { id: 'write', name: 'Write a new file', text: 'Say what it should be about. Uses AI.', from: 'A letter or a summary from this file. Uses AI.', exts: SOURCE_EXTS, files: true },
      { id: 'proof', name: 'Proofread or translate', text: 'Only the words change, the layout stays. Uses AI.', exts: ['.docx'] },
      { id: 'letters', name: 'Letters from a table', text: 'The same letter for each row of an Excel table.', exts: ['.docx', ...BOOK_EXTS], many: ['Letters from a table', 'One letter for each row of the table.'], files: true, most: 2 },
      { id: 'next', name: 'Next year’s report', text: 'The same report with new years and an empty column.', exts: ['.docx'], files: true },
      { id: 'bill', name: 'Make an invoice', text: 'As PDF, Word and XML. Your buyers are remembered.', exts: [], none: true },
    ],
  },
  {
    name: 'Office work',
    tone: 'result',
    jobs: [
      { id: 'invoices', name: 'Invoice table', text: 'Supplier, date, VAT and total, for one invoice or thirty.', exts: [...CONVERT_EXTS, '.xml'], many: ['Invoice table', 'All invoices in one Excel table.'], files: true },
      { id: 'bank', name: 'Sort a bank statement', text: 'Payments by category, with the sums of each month.', exts: [...CONVERT_EXTS, '.xml'], many: ['Sort bank statements', 'All payments in one Excel file.'], files: true },
      { id: 'paid', name: 'Paid or not', text: 'Your invoices against the bank statement.', exts: [...CONVERT_EXTS, '.xml'], many: ['Paid or not', 'The invoices against the bank statement.'], files: true },
      { id: 'hide', name: 'Hide private data', text: 'Names, codes and accounts, before you share a file.', exts: ['.docx', '.pdf', '.txt', '.md'] },
      { id: 'back', name: 'Names back', text: 'Puts hidden names back, after an AI worked on the file.', exts: ['.docx', '.txt', '.md'] },
    ],
  },
]
export const JOBS = GROUPS.flatMap((g) => g.jobs)

/** What a file is, and which jobs that suggests. */
const KINDS = { report: 'Annual report', invoice: 'Invoice', statement: 'Bank statement', contract: 'Contract', table: 'Table', scan: 'Scan or photo', slides: 'Presentation', hidden: 'With hidden names' }
const SUITS = { report: ['check', 'next', 'summarize'], invoice: ['invoices'], statement: ['bank'], contract: ['dates', 'ask'], table: ['summarize'], scan: ['pdf', 'excel'], slides: ['restyle'], hidden: ['back'] }
const told = new WeakMap() // file -> { kind, year }
const LOOKED = 40 * 1024 * 1024 // a larger one would only be sent around

const suited = (files) => {
  const kinds = files.map((f) => (told.get(f) || {}).kind).filter(Boolean)
  if (!kinds.length || kinds.length < files.length) return []
  if (files.length === 1) return SUITS[kinds[0]] || []
  if (kinds.includes('statement') && kinds.some((k) => k === 'invoice' || k === 'table')) return ['paid']
  if (files.length === 2 && kinds.every((k) => k === 'table')) return ['match']
  if (kinds.every((k) => k === 'report')) return files.length === 2 ? ['compare'] : ['check']
  if (kinds.every((k) => k === kinds[0])) return { invoice: ['invoices'], statement: ['bank'], contract: ['dates'], scan: ['pages'] }[kinds[0]] || []
  return []
}

const HEADS = { check: 'Check a report for mistakes', compare: 'Compare two files' }
const MOST = 30

/** The first page: files go in, then Klade asks what they should become. only: one of the doors, when it was chosen above.
    single: several pictures are the pages of one document. */
export default function Start({ only, files, onFiles, single, onSingle, text, onText, pasting, onPasting, onChoose, starting, error }) {
  const id = useId()
  const second = useRef(null)
  const more = useRef(null)
  const [warn, setWarn] = useState('')
  const has = pasting ? text.trim().length > 0 : files.length > 0
  const pictures = files.length > 1 && files.every((f) => PICTURE_EXTS.includes(extOf(f.name)))
  const several = !pasting && files.length > 1 && !(pictures && single)
  const exts = only ? CONVERT_EXTS : ALL_EXTS
  /** Names cannot come back into a file that hides none. */
  const bare = (d) => d.id === 'back' && !pasting && files.length === 1 && !['hidden', undefined].includes((told.get(files[0]) || {}).kind)
  /** Whether a job can start with what is there. Without a file every job can be opened, and asks for its files itself. */
  const fits = (d) => {
    if (!has || d.none) return true
    if (pasting) return !d.files && d.id !== 'compare'
    if (several && !d.many) return false
    if (d.id === 'compare' && (files.length > 2 || (pictures && single))) return false
    if (d.most && files.length > d.most) return false
    if (bare(d)) return false
    return files.every((f) => d.exts.includes(extOf(f.name)))
  }

  // Klade looks into every new file for a moment
  const [, seen] = useState(0)
  useEffect(() => {
    if (only || pasting) return
    files.filter((f) => !told.has(f) && f.size < LOOKED).forEach((f) => {
      told.set(f, {})
      api.recognise(f).then(
        (d) => {
          told.set(f, d)
          seen((n) => n + 1)
        },
        () => {},
      )
    })
  }, [files, only, pasting])
  const best = pasting || starting ? [] : suited(files)

  const add = (list) => {
    const good = [...list].filter((f) => isAllowed(f, exts))
    const all = [...files, ...good.filter((f) => !files.some((x) => x.name === f.name && x.size === f.size && x.lastModified === f.lastModified))]
    setWarn(good.length < list.length ? 'Some files were left out, because Klade cannot read them.' : all.length > MOST ? `Only the first ${MOST} files were taken.` : '')
    if (good.length) onFiles(all.slice(0, MOST))
  }
  // files that were copied in Explorer, or a screenshot
  const paste = useRef(null)
  paste.current = (e) => {
    const list = [...e.clipboardData.files]
    if (pasting || starting || !list.length || writingIn(e.target)) return
    e.preventDefault()
    add(list)
  }
  useEffect(() => {
    const onPaste = (e) => paste.current(e)
    document.addEventListener('paste', onPaste)
    return () => document.removeEventListener('paste', onPaste)
  }, [])

  // a file can be dropped anywhere on the page
  const [over, setOver] = useState(false)
  const drop = useRef(null)
  drop.current = (e) => {
    setOver(false)
    if (e.defaultPrevented || !e.dataTransfer || !e.dataTransfer.files.length) return
    e.preventDefault()
    if (!pasting && !starting) add(e.dataTransfer.files)
  }
  useEffect(() => {
    let timer
    const onOver = (e) => {
      if (!e.dataTransfer || ![...e.dataTransfer.types].includes('Files')) return
      e.preventDefault()
      setOver(true)
      clearTimeout(timer)
      timer = setTimeout(() => setOver(false), 250) // it comes again and again while the file is above the page
    }
    const onDrop = (e) => drop.current(e)
    document.addEventListener('dragover', onOver)
    document.addEventListener('drop', onDrop)
    return () => {
      clearTimeout(timer)
      document.removeEventListener('dragover', onOver)
      document.removeEventListener('drop', onDrop)
    }
  }, [])

  const open = (d) => {
    if (d.none) onChoose(d.id)
    else if (d.id === 'compare' && files.length === 1) second.current.click()
    else onChoose(d.id, several)
  }
  const door = (d) => {
    const deck = d.id === 'summarize' && !pasting && deckAmong(files)
    const [name, hint] = deck ? ['Slides', `In the look of ${deck.name}. Uses AI.`] : several && d.many ? d.many : [d.name, has && !several && d.from ? d.from : d.text]
    const fit = fits(d)
    return (
      <li key={d.id}>
        <button type="button" data-best={(fit && best.includes(d.id)) || undefined} disabled={!fit || starting} onClick={() => open(d)} title={!fit && files.length ? (files.length > 1 ? 'Not from these files' : `Not from ${extOf(files[0].name)} files`) : undefined}>
          <svg viewBox="0 0 64 40" aria-hidden="true">
            {ART[d.id]}
          </svg>
          <span>
            <b>
              {name}
              {fit && best.includes(d.id) && <i>Fits</i>}
            </b>
            <small>{bare(d) ? 'Nothing is hidden in this file.' : hint}</small>
          </span>
        </button>
      </li>
    )
  }
  return (
    <section
      className="start"
      data-over={over || undefined}
      data-one={only || undefined}
      aria-labelledby={`${id}-h`}
    >
      <h1 id={`${id}-h`}>{HEADS[only] || (!has ? 'Drop a file, or pick a job first' : several ? `What should these ${files.length} files become?` : 'What should it become?')}</h1>
      {pasting ? (
        <div className="start-paste">
          <textarea value={text} onChange={(e) => onText(e.target.value)} placeholder="Paste the text here" aria-label="Text" rows={8} autoFocus />
          <button type="button" className="link" onClick={() => onPasting(false)}>
            Use a file instead
          </button>
        </div>
      ) : has ? (
        <>
          <ul className="start-files">
            {files.map((f, i) => (
              <li key={`${f.name}-${i}`} className="start-file">
                <Page width={files.length > 1 ? 20 : 26} height={files.length > 1 ? 20 : 26} />
                <span className="start-name" translate="no">{f.name}</span>
                <span className="chip-meta">{bytes(f.size)}</span>
                {KINDS[(told.get(f) || {}).kind] && <span className="start-kind">{told.get(f).year ? `${KINDS[told.get(f).kind]} ${told.get(f).year}` : KINDS[told.get(f).kind]}</span>}
                <button type="button" className="icon-btn" onClick={() => onFiles(files.filter((x) => x !== f))} aria-label={`Remove ${f.name}`} title="Remove">
                  <Close width={16} height={16} />
                </button>
              </li>
            ))}
          </ul>
          <div className="start-more">
            <button type="button" className="link" onClick={() => more.current.click()}>
              Add another file
            </button>
            {pictures && (
              <div className="seg seg-sm" role="radiogroup" aria-label="These pictures are">
                {[
                  [true, 'Pages of one document'],
                  [false, 'Separate documents'],
                ].map(([v, name]) => (
                  <label key={name}>
                    <input type="radio" name={`${id}-single`} checked={single === v} onChange={() => onSingle(v)} />
                    <span>{name}</span>
                  </label>
                ))}
              </div>
            )}
          </div>
        </>
      ) : (
        <>
          <DropZone
            exts={exts}
            onFiles={add}
            row={!only}
            title={only === 'compare' ? 'Drop both files here' : only === 'check' ? 'Drop the report here' : 'Drop a report, a table or a letter'}
            hint={only === 'compare' ? 'This year’s and last year’s report, or a draft and the final version.' : 'Word, PDF, Excel, a scan or a photo. One file or several.'}
          />
          {only !== 'compare' && (
            <button type="button" className="link start-link" onClick={() => onPasting(true)}>
              Paste text instead
            </button>
          )}
        </>
      )}
      <input ref={more} className="vh" type="file" multiple tabIndex={-1} aria-hidden="true" accept={exts.join(',')} onChange={(e) => (add(e.target.files), (e.target.value = ''))} />
      <input
        ref={second}
        className="vh"
        type="file"
        tabIndex={-1}
        aria-hidden="true"
        accept={CONVERT_EXTS.join(',')}
        onChange={(e) => {
          const other = e.target.files[0]
          e.target.value = ''
          if (!other) return
          if (isAllowed(other, CONVERT_EXTS)) onChoose('compare', false, other)
          else setWarn('Klade cannot read this kind of file.')
        }}
      />
      {only ? (
        <div className="row start-go">
          <button type="button" className="btn primary" disabled={!has || starting} onClick={() => open(JOBS.find((d) => d.id === only))}>
            {only === 'check' ? 'Check now' : files.length === 1 ? 'Choose the second file' : 'Compare now'}
          </button>
        </div>
      ) : (
        <div className="jobs">
          {GROUPS.map((g) => (
            <section key={g.name} data-tone={g.tone} aria-label={g.name}>
              <h2>{g.name}</h2>
              <ul>{g.jobs.map(door)}</ul>
            </section>
          ))}
        </div>
      )}
      {(warn || error) && (
        <p className="notice" data-tone="error" role="alert">
          <Alert width={16} height={16} />
          <span>{warn || error}</span>
        </p>
      )}
    </section>
  )
}
