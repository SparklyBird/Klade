import { useId, useState } from 'react'
import { Close } from './Icons.jsx'

export const CHECK_ALL = ['sums', 'statements', 'text', 'small', 'typing']
export const CHECK = { rules: CHECK_ALL, rounding: 0, gone: [], there: [], closer: false }
export const COMPARE = { how: '', numbers: true, texts: true, digits: true, skip: '' }

const LOOK_FOR = [
  ['sums', 'Sums and totals', 'Every column and every row is added up again.'],
  ['statements', 'Balance sheet and notes', 'Both sides are equal, every amount is the same in its note, last year’s profit is carried over.'],
  ['text', 'Amounts in sentences', 'Years, amounts and words like “rose” or “fell” fit the tables.'],
  ['small', 'Dates and gaps', 'Dates that do not exist, wrong page numbers, places nobody filled in, a word that stands twice.'],
  ['typing', 'Typing mistakes', 'Words that no dictionary has, in Latvian, English and Russian.'],
]
const PARTS = [
  ['numbers', 'Amounts in tables', 'Every row that stands in both files, with the difference and how much that is in %.'],
  ['texts', 'Sentences', 'What is new, what is gone, and which words are different.'],
  ['digits', 'Sentences with another number', 'Also those where only a number, a date or a year is different.'],
]
const MOST = 20

/** One thing to choose, as a card with a tick. */
function Pick({ on, off, name, text, tag, onChange, children }) {
  return (
    <label className="pick" data-on={on || undefined} data-off={off || undefined}>
      <input type="checkbox" checked={on} disabled={off} onChange={(e) => onChange(e.target.checked)} />
      <span>
        <b>
          {name}
          {tag && <i>{tag}</i>}
        </b>
        <small>{text}</small>
        {children}
      </span>
    </label>
  )
}

/** Words one after the other, each can be taken out again. */
function Words({ name, hint, list, onChange }) {
  const id = useId()
  const [text, setText] = useState('')
  const add = () => {
    const fresh = text.split(/[;\n]/).map((w) => w.trim().replace(/\s+/g, ' ').slice(0, 120)).filter((w, i, all) => w && all.indexOf(w) === i && !list.includes(w))
    setText('')
    if (fresh.length) onChange([...list, ...fresh].slice(0, MOST))
  }
  return (
    <div className="field own-words">
      <label className="label" htmlFor={id}>
        {name}
      </label>
      <div className="words-in">
        {list.map((w) => (
          <span key={w} className="word">
            <span translate="no">{w}</span>
            <button type="button" onClick={() => onChange(list.filter((x) => x !== w))} aria-label={`Remove ${w}`} title="Remove">
              <Close width={13} height={13} />
            </button>
          </span>
        ))}
        <input
          id={id}
          value={text}
          maxLength={600}
          disabled={list.length >= MOST}
          placeholder={list.length ? 'One more' : hint}
          onChange={(e) => setText(e.target.value)}
          onBlur={add}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.nativeEvent.isComposing) {
              e.preventDefault()
              add()
            } else if (e.key === 'Backspace' && !text && list.length) onChange(list.slice(0, -1))
          }}
        />
      </div>
    </div>
  )
}

/** What a check looks for. ai: { ready, cloud, onOpenSettings } where the model can be asked for as well. */
export function CheckChoices({ value, onChange, ai }) {
  const set = (more) => onChange({ ...value, ...more })
  return (
    <>
      <div className="picks">
        {LOOK_FOR.map(([id, name, text]) => (
          <Pick key={id} name={name} text={text} on={value.rules.includes(id)} onChange={(on) => set({ rules: CHECK_ALL.filter((r) => (r === id ? on : value.rules.includes(r))) })} />
        ))}
        {ai && (
          <Pick name="Contradictions" tag="AI" text="The AI reads the text and shows places that cannot both be true. This takes a few minutes." on={ai.ready && value.closer} off={!ai.ready} onChange={(closer) => set({ closer })}>
            {!ai.ready ? (
              <button type="button" className="link" onClick={ai.onOpenSettings}>
                Set up AI
              </button>
            ) : (
              ai.cloud && <small>{`The text is sent to ${ai.cloud} for this.`}</small>
            )}
          </Pick>
        )}
      </div>
      <div className="asked-more">
        <Words name="Must not be in it any more" hint="For example last year’s auditor" list={value.gone} onChange={(gone) => set({ gone })} />
        <Words name="Has to be in it" hint="For example the registration number" list={value.there} onChange={(there) => set({ there })} />
        <label className="field">
          <span className="label">Rounding</span>
          <select value={value.rounding} onChange={(e) => set({ rounding: Number(e.target.value) })}>
            <option value={0}>Every difference counts</option>
            {[1, 2, 5, 10].map((n) => (
              <option key={n} value={n}>{`Up to ${n} is only rounding`}</option>
            ))}
          </select>
        </label>
      </div>
    </>
  )
}

/** How two files are compared, and what of it is shown. */
export function CompareChoices({ value, onChange }) {
  const id = useId()
  const set = (more) => onChange({ ...value, ...more })
  return (
    <>
      <div className="picks">
        {PARTS.map(([part, name, text]) => (
          <Pick key={part} name={name} text={text} on={value[part] && (part !== 'digits' || value.texts)} off={part === 'digits' && !value.texts} onChange={(on) => set({ [part]: on })} />
        ))}
      </div>
      <div className="asked-more">
        <div className="field">
          <span className="label">What are they?</span>
          <div className="seg" role="radiogroup" aria-label="What are they?">
            {[
              ['', 'Klade decides'],
              ['years', 'Two years'],
              ['versions', 'Two versions of one file'],
            ].map(([how, name]) => (
              <label key={how}>
                <input type="radio" name={`${id}-how`} checked={value.how === how} onChange={() => set({ how })} />
                <span>{name}</span>
              </label>
            ))}
          </div>
        </div>
        <label className="field">
          <span className="label">Small differences</span>
          <select value={value.skip} onChange={(e) => set({ skip: e.target.value })}>
            <option value="">Show all</option>
            {['1', '10', '1%', '5%', '10%'].map((n) => (
              <option key={n} value={n}>{`Leave out up to ${n.replace('%', ' %')}`}</option>
            ))}
          </select>
        </label>
      </div>
    </>
  )
}

/** The same choices on a finished result: something else is looked for in the same files. */
export function AskAgain({ name, start, value, busy, onAgain, children }) {
  const [now, setNow] = useState(value)
  const same = JSON.stringify(now) === JSON.stringify(value)
  return (
    <details className="helper-left other-look">
      <summary>{name}</summary>
      {children(now, setNow)}
      <div className="row">
        <button type="button" className="btn primary" disabled={busy || same} onClick={() => onAgain(now)}>
          {start}
        </button>
      </div>
    </details>
  )
}
