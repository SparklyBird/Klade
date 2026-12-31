import { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { writingIn } from './format.js'
import { readPaste, takeCopies, wishesFor } from './files.js'
import { translated } from './i18n.js'
import { Alert, Check, Clip, Close, Page, Undo } from './Icons.jsx'

const LOOK_EXAMPLES = ['Make it dark green', 'Mark amounts above 1000 in red', 'Lines around every cell, header on the left', 'Font Arial 10, no stripes']
const ADD_EXAMPLES = ['A chart from the first table', 'A table of all people and what they do'] // a workbook can get new sheets
const PLAN_EXAMPLES = ['The pins of the connectors too', 'The pins of all parts'] // a circuit diagram, which has no amounts
const EXAMPLES = ['Make all titles dark red', 'Shorten the text on slide 4', 'Move slide 3 to the end']

/** What people can say beside the other jobs. */
const OFFICE = {
  bank: ['All Rimi payments are groceries', 'How much was spent on fuel?', 'What was the largest payment?'],
  invoices: ['Sort them by date', 'How much VAT is in all of them?', 'Take out the second invoice'],
  receipts: ['Put everything from Rimi into groceries', 'How much was paid in cash?', 'Sort them by total'],
  accounts: ['Everything from Circle K is fuel', 'Confirm all of them', 'How much was paid to suppliers?'],
  paid: ['How much is still open?', 'The first invoice was paid in cash', 'How many are overdue?'],
  letters: ['Letters only for customers from Riga', 'Leave out the second row'],
  proof: ['Leave the headings as they are', 'Write “customer” instead of “client” everywhere', 'Make the first text more formal'],
  hide: ['Leave the names of companies visible', 'Use black bars', 'Hide the word '],
  next: ['Leave the first sentence as it was', 'The report is from 2024'],
  pages: ['Put the last page first', 'Take out page 2', 'Split it after every 2 pages', 'Turn page 1 to the left'],
  dates: ['Remind me two weeks before', 'Leave out the first date', 'What happens when I miss a deadline?'],
  calc: ['Take the rates of January 2027', 'Add a column with 5% more', 'How much is it in total?'],
  pay: ['Leave out the first payment', 'Pay on 10 January', 'How much is it in total?'],
  slips: ['Payslips in Russian', 'None for the second person', 'Take December 2026'],
  balance: ['Only for the first partner', 'Up to 31 December 2026', 'Who owes the most?'],
  partners: ['Take the first one out', 'How many are not in order?'],
  match: ['Which rows are missing in the second list?', 'Compare by the first column'],
  bill: ['3 hours of consulting at 50 EUR', 'It has to be paid in 30 days', 'The buyer is '],
  explain: ['Why did the costs go up?', 'Make the part about results shorter', 'We plan to '],
  contract: ['How can I end it?', 'What does it cost in total?', 'Leave out the parties'],
  digest: ['Shorter', 'Leave out the second point', 'What does it say about costs?'],
  minutes: ['New task: Anna calls the carpenter by 20 January', 'Peter was there too', 'The place is '],
  swap: ['Riga becomes Liepaja', 'Leave the first place as it is'],
  hours: ['Anna is on vacation from 12 to 16 January', 'Peter worked 10 hours on 15 January', 'Laura works half time'],
  join: ['Sums by month', 'Leave out the last file', 'Sort by date'],
  stamp: ['The stamp on all pages', 'Make it red', 'Put it at the top right'],
  form: ['Write the date of today', 'The contact person is '],
  names: ['Folders by month', 'Names without the amount', 'Keep the name of the first file'],
  mail: ['Write that we agree', 'Shorter and friendlier', 'Who has to do what?'],
  check: ['The first one is right', 'Do any sentences contradict each other?', 'What does the report say about loans?'],
  compare: ['What changed most?', 'What does the new file say about loans?'],
}

/** An example in the language of the window. One that ends with a space goes on with the user's own words. */
const spoken = (t) => (t.endsWith(' ') ? translated(`${t.trim()} …`).replace(/\s*(\.\.\.|…)$/, ' ') : translated(t))

function Reply({ entry, now, onOpenSlide, onNew }) {
  if (entry.status === 'working') {
    return (
      <p className="reply working" role="status">
        {entry.message || 'Working'}
      </p>
    )
  }
  if (entry.status === 'cancelled') return <p className="reply note">Stopped. Nothing was changed.</p>
  return (
    <div className="reply">
      {entry.answer && <p translate="no">{entry.answer}</p>}
      {entry.quote && (
        <q>
          <span translate="no">{entry.quote}</span>
          {(entry.file || entry.page) && (
            <span className="src-page">
              {' '}
              {entry.file}
              {entry.page ? ` Page ${entry.page}` : ''}
            </span>
          )}
        </q>
      )}
      <ul>
        {entry.done.map((t) => (
          <li key={t} data-tone="ok">
            <Check width={16} height={16} />
            <span>{t}</span>
          </li>
        ))}
        {entry.failed.map((t) => (
          <li key={t} data-tone="warn">
            <Alert width={16} height={16} />
            <span>{t}</span>
          </li>
        ))}
      </ul>
      {entry.elsewhere === 'write' && (
        <p className="reply-slides">
          <button type="button" className="btn ghost" onClick={() => onNew(entry.text)}>
            Write a new file
          </button>
        </p>
      )}
      {entry.slides.length > 0 && entry.version === now && (
        <p className="reply-slides">
          {entry.slides.slice(0, 6).map((n) => (
            <button key={n} type="button" className="btn ghost" onClick={() => onOpenSlide(n)}>
              Slide {n}
            </button>
          ))}
        </p>
      )}
    </div>
  )
}

function Files({ files, onRemove }) {
  if (!files || files.length === 0) return null
  return (
    <ul className="files">
      {files.map((f, i) => (
        <li key={f.id || i} title={f.path || (f.id ? 'A temporary copy. It is gone when you close Klade.' : f.name)}>
          {f.kind === 'image' && f.id ? <img src={api.pictureUrl(f.id)} alt="" /> : <Page width={18} height={18} />}
          <span className="files-name">{f.name}</span>
          {onRemove && (
            <button type="button" className="icon-btn" onClick={() => onRemove(f)} aria-label={`Remove ${f.name}`}>
              <Close width={14} height={14} />
            </button>
          )}
        </li>
      ))}
    </ul>
  )
}

/** The border between slides and chat. Drag it, use the arrow keys, or double-click for the usual width. */
function Grip({ onWidth }) {
  const drag = (e) => {
    e.preventDefault()
    const el = e.currentTarget
    el.setPointerCapture(e.pointerId)
    const move = (m) => onWidth(window.innerWidth - m.clientX)
    const stop = () => {
      el.removeEventListener('pointermove', move)
      el.removeEventListener('pointerup', stop)
      el.removeEventListener('pointercancel', stop)
    }
    el.addEventListener('pointermove', move)
    el.addEventListener('pointerup', stop)
    el.addEventListener('pointercancel', stop)
  }
  return (
    <div
      className="chat-grip"
      role="separator"
      aria-orientation="vertical"
      aria-label="Width of the chat"
      title="Drag to change the width. Double-click resets it."
      tabIndex={0}
      onPointerDown={drag}
      onDoubleClick={() => onWidth(0)}
      onKeyDown={(e) => {
        const step = { ArrowLeft: 24, ArrowRight: -24 }[e.key]
        if (!step) return
        e.preventDefault()
        onWidth(e.currentTarget.parentElement.clientWidth + step)
      }}
    />
  )
}

/** Changes to the slides in plain words. */
export default function Chat({ job, ready, shown, onOpenSettings, opened, partName, onOpenSlide, onNew, onSend, onStop, onUndo, error, onHide, onWidth, converting, cloud, office }) {
  const [text, setText] = useState('')
  const [files, setFiles] = useState([])
  const [trouble, setTrouble] = useState([])
  const [taking, setTaking] = useState(false)
  const [over, setOver] = useState(false)
  const [back, setBack] = useState(0) // how far the arrow key went into earlier requests
  const field = useRef(null)
  const end = useRef(null)
  const entries = (job && job.chat) || []
  const last = entries[entries.length - 1]
  const working = !!last && last.status === 'working'
  const convert = converting || !!(job && job.suit) // a workbook or PDF instead of slides
  const slides = !!job && job.status === 'done' && !!job.result && (job.result.kind === 'pptx' || !!job.suit)
  const book = convert && !!job && !!job.result && job.result.kind === 'xlsx'
  const word = !!job && job.status === 'done' && !!job.result && job.result.kind === 'docx' // "Another look" can end in a Word file
  const done = !!job && job.status === 'done'
  const open = (slides || (office && done)) && ready
  const ideas = (job && job.ideas) || []

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' })
  }, [entries.length, last && last.status])

  useEffect(() => {
    const el = field.current
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight + 2, 180)}px`
  }, [text, shown])

  useEffect(() => {
    setFiles([])
    setTrouble([])
  }, [job && job.id])

  const write = (words) => {
    setText(words)
    field.current.focus()
  }

  const take = async (coming) => {
    setTaking(true)
    setTrouble([])
    try {
      const got = await coming
      setFiles((now) => [...now, ...got.files.filter((f) => !now.some((x) => x.id === f.id))].slice(-8))
      setTrouble(got.errors)
      if (got.text) setText((t) => (t ? `${t} ${got.text}` : got.text))
    } catch (e) {
      setTrouble([e.message])
    } finally {
      setTaking(false)
      field.current?.focus()
    }
  }

  // Ctrl + V works anywhere in the window, not only in the field. Other text fields keep their own.
  const paste = useRef(null)
  paste.current = (e) => {
    const other = writingIn(e.target)
    if (office || !open || !shown || document.querySelector('dialog[open]') || (other && other !== field.current)) return
    const coming = readPaste(e)
    if (coming) {
      e.preventDefault()
      take(coming)
    } else if (!other && e.clipboardData.getData('text/plain').trim()) {
      e.preventDefault()
      write(`${text}${text ? ' ' : ''}${e.clipboardData.getData('text/plain').trim()}`)
    }
  }
  useEffect(() => {
    const onPaste = (e) => paste.current(e)
    document.addEventListener('paste', onPaste)
    return () => document.removeEventListener('paste', onPaste)
  }, [])

  const send = async () => {
    const words = text.trim()
    if (!words || !open || working || taking) return
    const given = files
    setText('')
    setFiles([])
    setTrouble([])
    setBack(0)
    if (!(await onSend(words, given))) {
      setText(words)
      setFiles(given)
    }
  }

  const recall = (step) => {
    const said = [...new Set(entries.map((e) => e.text))]
    const n = Math.min(said.length, Math.max(0, back + step))
    setBack(n)
    setText(n ? said[said.length - n] : '')
  }

  const wishes = office || text.trim() ? [] : wishesFor(files, opened, convert)
  const plan = !!(job && job.suit && job.suit.plan) // while a file is read there is no job.suit yet
  const examples = office === 'check' && job && job.audit && job.audit.plan ? ['The first one is right', 'What is connected to U1?'] : office ? OFFICE[office] || [] : convert ? [...(!book ? [] : plan ? PLAN_EXAMPLES : ADD_EXAMPLES), ...LOOK_EXAMPLES.filter((x) => !plan || !x.includes('amounts'))] : [...EXAMPLES, ...(ideas.length ? ideas.slice(0, 2).map((t) => `Add a slide about "${t}"`) : ['Add a slide about '])]

  return (
    <aside
      className="chat"
      aria-label="Chat"
      data-over={over || undefined}
      onDragOver={(e) => {
        if (office || !open || !e.dataTransfer.types.includes('Files')) return
        e.preventDefault()
        setOver(true)
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setOver(false)
      }}
      onDrop={(e) => {
        if (office || !open || !e.dataTransfer.files.length) return
        e.preventDefault()
        setOver(false)
        take(takeCopies(e.dataTransfer.files))
      }}
    >
      <Grip onWidth={onWidth} />
      <header className="chat-head">
        <h2>Ask for changes</h2>
        <button type="button" className="btn ghost" disabled={!(slides || office) || !job || !job.undo || working} onClick={onUndo} title="Undo the last change (Ctrl + Z)">
          <Undo width={16} height={16} /> Undo
        </button>
        <button type="button" className="icon-btn chat-hide" onClick={onHide} aria-label="Hide the chat" title="Hide the chat">
          <Close />
        </button>
      </header>

      <div className="chat-log" aria-live="polite">
        {entries.length === 0 && word && !office && (
          <div className="chat-start">
            <p>The chat changes slides, workbooks and PDF files. For a Word file it does not work.</p>
          </div>
        )}
        {entries.length === 0 && (!word || office) && (
          <div className="chat-start">
            <p>
              {slides || office
                ? 'Write what to change, in your own words and any language.'
                : `${convert ? 'Convert the file' : 'Make the slides'} first. Then write here what to change, in your own words and any language.`}
            </p>
            <ul>
              {examples.map((t) => (
                <li key={t}>
                  <button type="button" disabled={!open} onClick={() => write(spoken(t))}>
                    {t.trim()}
                    {t.endsWith(' ') && ' …'}
                  </button>
                </li>
              ))}
            </ul>
            <p className="note">
              {office
                ? 'The AI only picks what to do, Klade does it. Sums and dates are calculated by Klade. Undo takes the last request back.'
                : book
                ? 'The AI picks what to do, Klade does it. Charts use the numbers of the tables, pins are read from the lines of a drawing, and new tables hold only what the document says. Words and numbers of the document stay as they are.'
                : convert
                ? 'The chat changes only the look: colors, fonts, lines, marks, sheet names. Words and numbers stay as in the document. Attach an Excel file to copy its look.'
                : 'Paste a picture, a document or cells from Excel with Ctrl + V to use them on the slides. New facts need a quote from the report or from the file you attach.'}
            </p>
          </div>
        )}
        {entries.map((e) => (
          <article key={e.id}>
            <div className="asked">
              <Files files={e.files} />
              <p translate="no">{e.text}</p>
            </div>
            <Reply entry={e} now={job.version} onOpenSlide={onOpenSlide} onNew={onNew} />
          </article>
        ))}
        <div ref={end} />
      </div>

      <footer className="chat-foot">
        {[error, ...trouble].filter(Boolean).map((t) => (
          <p key={t} className="field-err" role="alert">
            {t}
          </p>
        ))}
        {(slides || office) && !ready && (
          <p className="note">
            The chat needs AI.{' '}
            <button type="button" className="link" onClick={onOpenSettings}>
              Open settings
            </button>
          </p>
        )}
        {open && office && cloud && (
          <p className="note">{cloud} gets your request and what stands in the list beside it.</p>
        )}
        {open && !office && convert && cloud && (
          <p className="note">
            {cloud} gets your request, the names of the tables and their column headings. Cells and text stay on this computer.
          </p>
        )}
        {open && opened > 0 && (
          <p className="note">
            Slide {opened} is open{partName ? `, ${partName.toLowerCase()} selected` : ''}. You can say "this slide" or "here".
          </p>
        )}
        {wishes.length > 0 && (
          <ul className="wishes" aria-label="Ideas for this file">
            {wishes.map((t) => (
              <li key={t}>
                <button type="button" onClick={() => write(spoken(t))}>
                  {t.trim()}
                  {t.endsWith(' ') && ' …'}
                </button>
              </li>
            ))}
          </ul>
        )}
        <div className="composer">
          <Files files={files} onRemove={(f) => setFiles((now) => now.filter((x) => x.id !== f.id))} />
          {taking && (
            <p className="note" role="status">
              Taking the file
            </p>
          )}
          <textarea
            ref={field}
            rows={1}
            maxLength={4000}
            aria-label="What to change"
            placeholder={office ? (ready ? 'What should change?' : 'The chat needs AI') : word ? 'Not for Word files' : !open ? (convert ? 'Convert the document first' : 'Make the slides first') : files.length ? 'What should I do with it?' : 'What should change?'}
            disabled={!open}
            value={text}
            onChange={(e) => {
              setText(e.target.value)
              setBack(0)
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault()
                send()
              } else if ((e.key === 'ArrowUp' && (!text || back > 0)) || (e.key === 'ArrowDown' && back > 0)) {
                e.preventDefault()
                recall(e.key === 'ArrowUp' ? 1 : -1)
              }
            }}
          />
          {!office && <button
            type="button"
            className="icon-btn clip"
            disabled={!open || taking}
            onClick={() => take(api.pickFiles())}
            aria-label="Attach files"
            title="Attach files (or paste them with Ctrl + V)"
          >
            <Clip />
          </button>}
          {working ? (
            <button type="button" className="btn ghost" onClick={onStop}>
              Stop
            </button>
          ) : (
            <button type="button" className="btn primary" disabled={!open || !text.trim() || taking} onClick={send}>
              Send
            </button>
          )}
        </div>
      </footer>
      {over && <p className="chat-drop">Drop files here to use them in your request</p>}
    </aside>
  )
}
