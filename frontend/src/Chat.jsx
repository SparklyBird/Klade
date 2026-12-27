import { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { writingIn } from './format.js'
import { readPaste, takeCopies, wishesFor } from './files.js'
import { translated } from './i18n.js'
import { Alert, Check, Clip, Close, Page, Undo } from './Icons.jsx'

const LOOK_EXAMPLES = ['Make it dark green', 'Mark amounts above 1000 in red', 'Lines around every cell, header on the left', 'Font Arial 10, no stripes']
const EXAMPLES = ['Make all titles dark red', 'Shorten the text on slide 4', 'Move slide 3 to the end']

/** An example in the language of the window. One that ends with a space goes on with the user's own words. */
const spoken = (t) => (t.endsWith(' ') ? translated(`${t.trim()} …`).replace(/\s*(\.\.\.|…)$/, ' ') : translated(t))

function Reply({ entry, now, onOpenSlide }) {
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
export default function Chat({ job, ready, shown, onOpenSettings, opened, partName, onOpenSlide, onSend, onStop, onUndo, error, onHide, onWidth, converting, cloud }) {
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
  const word = !!job && job.status === 'done' && !!job.result && job.result.kind === 'docx' // "Another look" can end in a Word file
  const open = slides && ready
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
    if (!open || !shown || document.querySelector('dialog[open]') || (other && other !== field.current)) return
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

  const wishes = text.trim() ? [] : wishesFor(files, opened, convert)
  const examples = convert ? LOOK_EXAMPLES : [...EXAMPLES, ...(ideas.length ? ideas.slice(0, 2).map((t) => `Add a slide about "${t}"`) : ['Add a slide about '])]

  return (
    <aside
      className="chat"
      aria-label="Chat"
      data-over={over || undefined}
      onDragOver={(e) => {
        if (!open || !e.dataTransfer.types.includes('Files')) return
        e.preventDefault()
        setOver(true)
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setOver(false)
      }}
      onDrop={(e) => {
        if (!open || !e.dataTransfer.files.length) return
        e.preventDefault()
        setOver(false)
        take(takeCopies(e.dataTransfer.files))
      }}
    >
      <Grip onWidth={onWidth} />
      <header className="chat-head">
        <h2>Ask for changes</h2>
        <button type="button" className="btn ghost" disabled={!slides || !job.undo || working} onClick={onUndo} title="Undo the last change (Ctrl + Z)">
          <Undo width={16} height={16} /> Undo
        </button>
        <button type="button" className="icon-btn chat-hide" onClick={onHide} aria-label="Hide the chat" title="Hide the chat">
          <Close />
        </button>
      </header>

      <div className="chat-log" aria-live="polite">
        {entries.length === 0 && word && (
          <div className="chat-start">
            <p>The chat changes slides, workbooks and PDF files. For a Word file it does not work.</p>
          </div>
        )}
        {entries.length === 0 && !word && (
          <div className="chat-start">
            <p>
              {slides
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
              {convert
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
            <Reply entry={e} now={job.version} onOpenSlide={onOpenSlide} />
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
        {slides && !ready && (
          <p className="note">
            The chat needs AI.{' '}
            <button type="button" className="link" onClick={onOpenSettings}>
              Open settings
            </button>
          </p>
        )}
        {open && convert && cloud && (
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
            placeholder={word ? 'Not for Word files' : !open ? (convert ? 'Convert the document first' : 'Make the slides first') : files.length ? 'What should I do with it?' : 'What should change?'}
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
          <button
            type="button"
            className="icon-btn clip"
            disabled={!open || taking}
            onClick={() => take(api.pickFiles())}
            aria-label="Attach files"
            title="Attach files (or paste them with Ctrl + V)"
          >
            <Clip />
          </button>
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
