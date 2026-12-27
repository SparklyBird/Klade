import { useId } from 'react'
import { Check, ChevronDown, Close, Page } from './Icons.jsx'
import { OpenResult } from './Sheets.jsx'
import SavedStyles from './SavedStyles.jsx'
import MainColor, { joinDesign, splitDesign } from './MainColor.jsx'

const KINDS = [
  ['xlsx', 'Excel'],
  ['pdf', 'PDF'],
]
export const LAYOUTS = [
  ['one', 'All on one sheet'],
  ['tables', 'One sheet per table'],
]

/** A small table in the colors of a look. */
export function TableArt({ look }) {
  const c = (v, other) => (v ? `#${v}` : other)
  const rows = [0, 1, 2, 3]
  const line = look.lines === 'none' ? 'none' : c(look.line_color, '#ccc')
  return (
    <svg viewBox="0 0 64 40" aria-hidden="true">
      <rect width="64" height="40" fill={c(look.paper, '#fff')} />
      <rect width="64" height="9" fill={c(look.header_fill, '#fff')} />
      {!look.header_fill && <path d="M0 9h64" stroke={c(look.header_line, '#222')} strokeWidth="1.200" />}
      {[5, 27, 47].map((x, i) => (
        <rect key={x} x={x} y="3.300" width={i ? 11 : 14} height="2.600" rx="1" fill={c(look.header_ink, '#000')} />
      ))}
      {rows.map((r) => (
        <g key={r}>
          {look.band && r % 2 === 1 && <rect y={9 + r * 6} width="64" height="6" fill={c(look.band)} />}
          {line !== 'none' && <path d={`M0 ${15 + r * 6}h64`} stroke={line} strokeWidth=".7" />}
          <rect x="5" y={11 + r * 6} width={[15, 11, 17, 13][r]} height="2" rx="1" fill={c(look.ink, '#000')} opacity=".55" />
          <rect x="30" y={11 + r * 6} width="8" height="2" rx="1" fill={c(look.ink, '#000')} opacity=".55" />
          {look.chips && r !== 1 ? (
            <rect x="46" y={10 + r * 6} width="14" height="4" rx="1" fill={['#bfe3cf', '', '#f5cfcf', '#f8dfbf'][r]} />
          ) : (
            <rect x="50" y={11 + r * 6} width="8" height="2" rx="1" fill={c(look.ink, '#000')} opacity=".55" />
          )}
        </g>
      ))}
      {look.lines === 'grid' && <path d="M23.500 0v40M43.500 0v40" stroke={line} strokeWidth=".7" />}
      <rect y="33" width="64" height="7" fill={c(look.total_fill, look.paper ? c(look.paper) : '#fff')} />
      {look.total_line !== 'none' && <path d="M0 33h64" stroke={c(look.total_ink || look.ink, '#000')} strokeWidth="1" />}
      <rect x="5" y="35.500" width="10" height="2.400" rx="1" fill={c(look.total_ink || look.ink, '#000')} />
      <rect x="29" y="35.500" width="10" height="2.400" rx="1" fill={c(look.total_ink || look.ink, '#000')} />
    </svg>
  )
}

export function Seg({ label, value, options, onChange }) {
  const name = useId()
  return (
    <div className="field">
      <span className="label" id={`${name}-l`}>
        {label}
      </span>
      <div className="seg seg-sm" role="radiogroup" aria-labelledby={`${name}-l`}>
        {options.map(([v, text]) => (
          <label key={v}>
            <input type="radio" name={name} checked={value === v} onChange={() => onChange(v)} />
            <span>{text}</span>
          </label>
        ))}
      </div>
    </div>
  )
}

export const TEXTS = [
  ['', 'As in the document'],
  ['justify', 'Justified'],
  ['left', 'Left'],
]
export const PAPERS = [
  ['same', 'Same as the original'],
  ['own', 'Klade style'],
]

/** Kind of file and look in one row. same: the original look can be kept. book: it is a workbook already. */
export function SuitPick({ suit, onSuit, looks, example, onExample, same, book, job }) {
  const id = useId()
  const own = splitDesign(suit.look)
  return (
    <>
      <div className="seg seg-sm" role="radiogroup" aria-label="Kind of file">
        {KINDS.filter(([kind]) => !book || kind === 'pdf').map(([kind, name]) => (
          <label key={kind}>
            <input type="radio" name={`${id}-kind`} checked={suit.kind === kind} onChange={() => onSuit({ kind })} />
            <span>{name}</span>
          </label>
        ))}
      </div>
      {suit.kind === 'xlsx' && (
        <div className="seg seg-sm" role="radiogroup" aria-label="Tables">
          {LAYOUTS.map(([layout, name]) => (
            <label key={layout} title={name}>
              <input type="radio" name={`${id}-layout`} checked={suit.layout === layout} onChange={() => onSuit({ layout })} aria-label={name} />
              <span>{layout === 'one' ? 'One sheet' : 'Per table'}</span>
            </label>
          ))}
        </div>
      )}
      {suit.kind === 'pdf' && same && (
        <div className="seg seg-sm" role="radiogroup" aria-label="Look">
          {PAPERS.map(([paper, name]) => (
            <label key={paper}>
              <input type="radio" name={`${id}-paper`} checked={suit.paper === paper} onChange={() => onSuit({ paper })} />
              <span>{name}</span>
            </label>
          ))}
        </div>
      )}
      {(suit.kind === 'xlsx' || suit.paper === 'own' || !same) &&
        (example ? (
          <>
            <span className="slim-name" translate="no" title={example.name}>
              {example.name}
            </span>
            <button type="button" className="icon-btn" onClick={() => onExample(null)} aria-label={`Remove ${example.name}`} title="Use a ready look">
              <Close width={14} height={14} />
            </button>
          </>
        ) : (
          <>
            <div className="slim-looks table-looks" role="radiogroup" aria-label="Look" style={{ '--n': looks.length }}>
              {looks.map((l) => (
                <label key={l.id} title={l.name}>
                  <input type="radio" name={`${id}-look`} checked={(own.name || 'word') === l.id} onChange={() => onSuit({ look: joinDesign(l.id, own.color) })} aria-label={l.name} />
                  <TableArt look={l} />
                </label>
              ))}
            </div>
            <MainColor short value={own.color} onChange={(color) => onSuit({ look: joinDesign(own.name || 'word', color) })} />
          </>
        ))}
      {(suit.kind === 'xlsx' || suit.paper === 'own' || !same) && (
        <SavedStyles
          short
          kind="sheets"
          current={{ options: { look: suit.look, layout: suit.layout, live: suit.live, text: suit.text }, file: example, job: job && job.id }}
          onUse={(s, file) => onSuit({ ...s.options, saved: s.id }, file)}
        />
      )}
    </>
  )
}

/** The three sheets as one row, so the workbook or the pages get the space. */
export function SlimSuit({ job, suit, onSuit, looks, example, onExample, inert, open, onExpand, onReset }) {
  const { check, same, book } = job.suit
  return (
    <div className="slim">
      <section className="slim-part" data-role="source" aria-label="Document">
        <Page width={18} height={18} />
        <span className="slim-name" translate={job.source ? 'no' : undefined} title={job.source}>
          {job.source || 'Document'}
        </span>
        <button type="button" className="link" onClick={onReset}>
          Start over
        </button>
      </section>
      <span className="op" aria-hidden="true">
        +
      </span>
      <section className="slim-part slim-style slim-suit" data-role="style" aria-label="Result as" inert={inert}>
        <SuitPick suit={suit} onSuit={onSuit} looks={looks} example={example} onExample={onExample} same={same} book={book} job={job} />
      </section>
      <span className="op" aria-hidden="true">
        =
      </span>
      <section className="slim-part slim-result" data-role="result" aria-label="Result">
        <OpenResult key={`${job.id}-${job.version}`} job={job} short />
      </section>
      <button type="button" className="btn ghost slim-more" onClick={onExpand} aria-expanded={open} title="Example file, sheets, formulas and notes">
        {check > 0 ? <span className="slim-badge">{check}</span> : <Check width={16} height={16} />}
        {open ? 'Fewer settings' : 'All settings'} <ChevronDown width={16} height={16} />
      </button>
    </div>
  )
}
