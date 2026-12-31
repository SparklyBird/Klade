import { useEffect, useId, useRef, useState } from 'react'
import { Alert, Check, Close, Download, Page } from './Icons.jsx'
import { api } from './api.js'
import { canChooseFolder, saveAs } from './save.js'
import { JINJA_EXTS, SOURCE_EXTS, STYLE_EXTS, bytes, extOf, isAllowed, kindName } from './format.js'
import MainColor, { joinDesign, splitDesign } from './MainColor.jsx'
import TextPick from './TextPick.jsx'
import { primaryOf, readableOn } from './theme.js'

/* ------------------------------------------------------------------------------------------------
   Shared pieces
------------------------------------------------------------------------------------------------ */
const TEXT_EXTS = ['.txt', '.md', '.markdown', '.html', '.htm', '.j2', '.jinja', '.jinja2']

function useExcerpt(file) {
  const [text, setText] = useState('')
  useEffect(() => {
    let live = true
    setText('')
    const ext = extOf(file?.name)
    if (!file || !TEXT_EXTS.includes(ext)) return undefined
    file
      .slice(0, 2400)
      .text()
      .then((raw) => {
        if (!live) return
        const plain = ext === '.html' || ext === '.htm' ? raw.replace(/<[^>]+>/g, ' ') : raw
        setText(plain.replace(/\s+/g, ' ').trim().slice(0, 240))
      })
      .catch(() => {})
    return () => {
      live = false
    }
  }, [file])
  return text
}

export function DropZone({ exts, onFile, onFiles, title, hint, compact, row }) {
  const [over, setOver] = useState(false)
  const [err, setErr] = useState('')

  const take = (list) => {
    const f = list && list[0]
    if (!f) return
    if (!isAllowed(f, exts)) {
      setErr(`${extOf(f.name) || 'That'} files are not supported here. Use ${exts.join(' ')}.`)
      return
    }
    setErr('')
    if (!onFiles) return onFile(f)
    const fits = [...list].filter((x) => isAllowed(x, exts))
    if (fits.length < list.length) setErr(`${list.length - fits.length} of ${list.length} files were left out. Klade cannot read them.`)
    onFiles(fits)
  }

  return (
    <>
      <label
        className="drop"
        data-over={over || undefined}
        data-compact={compact || undefined}
        data-row={row || undefined}
        onDragOver={(e) => {
          e.preventDefault()
          setOver(true)
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault()
          setOver(false)
          take(e.dataTransfer.files)
        }}
      >
        <input
          className="vh"
          type="file"
          multiple={!!onFiles}
          accept={exts.join(',')}
          onChange={(e) => {
            take(e.target.files)
            e.target.value = ''
          }}
        />
        <Page className="drop-icon" width={30} height={30} />
        <span className="drop-title">{title}</span>
        <span className="drop-hint">{hint}</span>
        <span className="drop-action">{onFiles ? 'Choose files' : 'Choose file'}</span>
      </label>
      {err && (
        <p className="field-err" role="alert">
          {err}
        </p>
      )}
    </>
  )
}

export function FileChip({ file, onClear, excerpt }) {
  return (
    <div className="chip">
      <Page className="chip-icon" width={22} height={22} />
      <div className="chip-main">
        <p className="chip-name" translate="no">
          {file.name}
        </p>
        <p className="chip-meta">{bytes(file.size)}</p>
      </div>
      <button type="button" className="icon-btn" onClick={onClear} aria-label={`Remove ${file.name}`}>
        <Close width={16} height={16} />
      </button>
      {excerpt && <p className="excerpt">{excerpt}</p>}
    </div>
  )
}

function DataPick({ data, onData }) {
  const id = useId()
  if (data) {
    return (
      <div className="mini">
        <span className="mini-name">{data.name}</span>
        <button type="button" className="icon-btn" onClick={() => onData(null)} aria-label={`Remove ${data.name}`}>
          <Close width={14} height={14} />
        </button>
      </div>
    )
  }
  return (
    <div className="mini">
      <label htmlFor={id} className="link">
        Add template data (JSON)
      </label>
      <input
        id={id}
        className="vh"
        type="file"
        accept=".json,application/json"
        onChange={(e) => {
          const f = e.target.files && e.target.files[0]
          if (f) onData(f)
          e.target.value = ''
        }}
      />
      <span className="mini-hint">Optional. Fills the placeholders in the Jinja2 template.</span>
    </div>
  )
}

/* ------------------------------------------------------------------------------------------------
   Source sheet
------------------------------------------------------------------------------------------------ */
export function SourceSheet({ mode, file, onFile, others = [], onOthers, single, text, onText, pasting, onPasting, data, onData, inert }) {
  const id = useId()
  const excerpt = useExcerpt(file)
  const jinja = !!file && JINJA_EXTS.includes(extOf(file.name))
  const summarize = mode === 'summarize'

  return (
    <section className="sheet" data-role="source" aria-labelledby={`${id}-h`} inert={inert}>
      <h2 className="tab" id={`${id}-h`}>
        {summarize ? 'Report to summarize' : 'File to convert'}
      </h2>
      <div className="sheet-body">
        {pasting ? (
          <>
            <label className="vh" htmlFor={`${id}-t`}>
              Pasted text
            </label>
            <textarea
              id={`${id}-t`}
              className="paste"
              value={text}
              onChange={(e) => onText(e.target.value)}
              placeholder={summarize ? 'Paste the report text here.' : 'Paste the text to convert here.'}
              rows={11}
              spellCheck={false}
            />
          </>
        ) : file ? (
          <>
            <FileChip file={file} excerpt={others.length ? '' : excerpt} onClear={() => (others.length ? onOthers(others.slice(1), others[0]) : onFile(null))} />
            {others.map((f, i) => (
              <FileChip key={`${f.name}-${i}`} file={f} onClear={() => onOthers(others.filter((x) => x !== f), file)} />
            ))}
            {others.length > 0 && <p className="note">{single ? 'These pictures are read as the pages of one document.' : 'All of them go into one presentation. The sources say which file a statement is from.'}</p>}
          </>
        ) : (
          <DropZone
            exts={SOURCE_EXTS}
            onFile={onFile}
            title={summarize ? 'Drop a report here' : 'Drop the document here'}
            hint={summarize ? 'Word, PDF or Excel. PowerPoint, CSV, text, Markdown and HTML work too.' : 'PDF, Word, PowerPoint, Excel, text, Markdown, HTML or Jinja2. Up to 100 MB.'}
          />
        )}
        {jinja && !pasting && <DataPick data={data} onData={onData} />}
        <button type="button" className="link" onClick={() => onPasting(!pasting)}>
          {pasting ? 'Use a file instead' : 'Paste text instead'}
        </button>
      </div>
    </section>
  )
}

/* ------------------------------------------------------------------------------------------------
   Style sheet
------------------------------------------------------------------------------------------------ */
/** The colors in use. With all slides in turn: one column each, its main color above its background. */
export function Swatches({ theme }) {
  const cells = theme.turns
    ? theme.turns.map((l) => ({ key: l.slide, c: l.accents[0], paper: l.paper, name: `Slide ${l.slide}` }))
    : [...theme.accents.slice(0, theme.paper ? 5 : 6), theme.paper].filter(Boolean).map((c, i) => ({ key: `${c}-${i}`, c }))
  if (cells.length === 0) return null
  return (
    <ul className="swatches" aria-label="Colors" style={{ '--n': cells.length }}>
      {cells.map(({ key, c, paper, name }, i) => {
        const title = [name, c, paper].filter(Boolean).join(', ')
        return (
          <li key={key} data-two={paper ? true : undefined} style={{ '--c': c, '--p': paper, '--i': i }} title={title}>
            <span className="vh">{title}</span>
          </li>
        )
      })}
    </ul>
  )
}

function ThemePreview({ theme, loading, letters }) {
  if (loading) return <p className="note">Reading the style.</p>
  if (!theme) {
    return <p className="note">Could not read the theme colors. The file is still used for layouts and styles.</p>
  }
  return (
    <div className="theme">
      <Swatches theme={theme} />
      {theme.kind === 'pptx' && <TextPick base={theme} {...letters} />}
      <dl className="facts">
        {theme.kind !== 'pptx' && theme.major && (
          <div>
            <dt>Headings</dt>
            <dd>{theme.major}</dd>
          </div>
        )}
        {theme.kind !== 'pptx' && theme.minor && (
          <div>
            <dt>Body text</dt>
            <dd>{theme.minor}</dd>
          </div>
        )}
        {theme.kind === 'pptx' && (
          <div>
            <dt>Layouts</dt>
            <dd>{theme.layouts}</dd>
          </div>
        )}
      </dl>
    </div>
  )
}

export const DESIGN_NAMES = { tide: 'Tide', blocks: 'Blocks', ledger: 'Ledger', signal: 'Signal', meadow: 'Meadow', ember: 'Ember' }

/** The title slide of each built-in design, drawn small. */
export function DesignArt({ id, colors }) {
  const [deep, paper, a, b, c, d] = colors
  const art = {
    tide: (
      <>
        <rect width="64" height="36" fill={deep} />
        <circle cx="60" cy="37" r="30" fill={a} opacity=".3" />
        <circle cx="60" cy="37" r="21" fill={a} opacity=".6" />
        <circle cx="60" cy="37" r="11" fill={b} />
      </>
    ),
    blocks: (
      <>
        <rect width="64" height="36" fill={a} />
        <path d="M37 0h9v9a9 9 0 0 1-9-9zM46 18h9v9h-9z" fill={deep} />
        <path d="M46 0h9v9h-9zM55 27h9v9a9 9 0 0 1-9-9z" fill={c} />
        <path d="M55 9h9v9h-9zM37 27a9 9 0 0 1 9 9h-9z" fill={b} />
        <circle cx="50.500" cy="13.500" r="3.500" fill={paper} />
        <circle cx="41.500" cy="22.500" r="3.500" fill={d} />
      </>
    ),
    ledger: (
      <>
        <rect width="64" height="36" fill={paper} />
        <rect x="42" width="22" height="36" fill={deep} />
        <path d="M44 6h16M45 10h15M47 14h13M49 18h11M47 22h13M45 26h15M44 30h16" stroke="#fff" strokeOpacity=".5" />
        <rect x="5" y="6" width="3" height="3" fill={a} />
      </>
    ),
    signal: (
      <>
        <rect width="64" height="36" fill={deep} />
        {[...Array(35).keys()].map((i) => (
          <circle key={i} cx={36 + (i % 7) * 4} cy={6 + Math.floor(i / 7) * 6} r={0.5 + ((i * 7) % 5) * 0.3} fill={i % 6 === 4 ? b : a} />
        ))}
      </>
    ),
    meadow: (
      <>
        <rect width="64" height="36" fill={paper} />
        <ellipse cx="56" cy="25" rx="17" ry="15" fill={c} opacity=".6" />
        <ellipse cx="60" cy="33" rx="13" ry="11" fill={a} />
        <circle cx="45" cy="34" r="6" fill={b} />
      </>
    ),
    ember: (
      <>
        <rect width="64" height="36" fill={deep} />
        <path d="M46 0h18v36H54z" fill={a} />
        <path d="M64 9v27H41z" fill={b} />
        <path d="M64 23v13H53z" fill="#fff" fillOpacity=".45" />
      </>
    ),
  }[id]
  const light = id === 'ledger' || id === 'meadow'
  return (
    <svg viewBox="0 0 64 36" aria-hidden="true">
      {art}
      <path d="M5 17h24M5 21h17" stroke={light ? deep : '#fff'} strokeWidth="2.400" />
    </svg>
  )
}

function DesignPick({ designs, value, color, onChange }) {
  const id = useId()
  return (
    <fieldset className="designs">
      <legend>Or pick a design</legend>
      <div className="designs-grid">
        <label>
          <input type="radio" name={id} checked={value === ''} onChange={() => onChange('')} />
          <span className="design-auto" style={color ? { background: stripes(designs.map((d) => d.colors[2])) } : undefined} />
          <span className="design-name">Match topic</span>
        </label>
        {designs.map((d) => (
          <label key={d.id}>
            <input type="radio" name={id} checked={value === d.id} onChange={() => onChange(d.id)} />
            <DesignArt id={d.id} colors={d.colors} />
            <span className="design-name">{DESIGN_NAMES[d.id] || d.id}</span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

/** One slide of the example deck: background, big shapes, title and text as lines. */
export function SlideArt({ look }) {
  const at = ([x, y, w, h]) => ({ x: x * 0.64, y: y * 0.36, width: w * 0.64, height: h * 0.36 })
  const line = ([x, y, w], color, up, width, key) => (
    <path key={key} d={`M${x * 0.64 + 1} ${y * 0.36 + up}h${width * w * 0.64}`} stroke={color} strokeWidth={up < 3 ? 2.4 : 1.2} />
  )
  return (
    <svg viewBox="0 0 64 36" aria-hidden="true">
      <rect width="64" height="36" fill={look.paper} />
      {look.shapes.map((s, i) => (
        <rect key={i} {...at(s.box)} fill={s.color} />
      ))}
      {look.title && line(look.title.box, look.title.color, 2.5, 0.6, 'title')}
      {[3, 7, 11].map((up, i) => line(look.text.box, look.text.color, up + 0.1, [0.7, 0.55, 0.62][i], up))}
    </svg>
  )
}

export const stripes = (colors) => `linear-gradient(115deg, ${colors.map((c, i) => `${c} ${(100 * i) / colors.length}% ${(100 * (i + 1)) / colors.length}%`).join(', ')})`

/** Only for examples whose slides do not look alike. */
function LookPick({ looks, value, onChange }) {
  const id = useId()
  return (
    <fieldset className="designs">
      <legend>Its slides look different. Which one to follow?</legend>
      <div className="designs-grid">
        {looks.map((l) => (
          <label key={l.slide}>
            <input type="radio" name={id} checked={value === String(l.slide)} onChange={() => onChange(String(l.slide))} />
            <SlideArt look={l} />
            <span className="design-name">Slide {l.slide}</span>
          </label>
        ))}
        <label>
          <input type="radio" name={id} checked={value === 'mix'} onChange={() => onChange('mix')} />
          <span className="design-auto" style={{ background: stripes(looks.map((l) => l.accents[0])) }} />
          <span className="design-name">All in turn</span>
        </label>
      </div>
    </fieldset>
  )
}

export function StyleSheet({ mode, file, onFile, theme, themeLoading, designs, design, onDesign, follow, onFollow, letters, saved, inert }) {
  const id = useId()
  const optional = mode === 'summarize'
  const own = splitDesign(design)
  const picked = designs.find((d) => d.id === own.name)
  return (
    <section className="sheet" data-role="style" aria-labelledby={`${id}-h`} inert={inert}>
      <h2 className="tab" id={`${id}-h`}>
        {optional ? 'Style (optional)' : 'Document to use as style'}
      </h2>
      <div className="sheet-body">
        {file ? (
          <>
            <FileChip file={file} onClear={() => onFile(null)} />
            <ThemePreview theme={theme} loading={themeLoading} letters={letters} />
            {!themeLoading && theme && theme.looks && theme.looks.length > 0 && (
              <LookPick looks={theme.looks} value={follow || String(theme.follows)} onChange={onFollow} />
            )}
          </>
        ) : (
          <DropZone
            exts={STYLE_EXTS}
            onFile={onFile}
            compact={optional}
            title={optional ? 'Drop a deck or Word file to copy its look' : 'Drop the style document here'}
            hint="PowerPoint or Word: .pptx .potx .docx .dotx"
          />
        )}
        {(file || !optional) && (
          <p className="note">Its backgrounds, colors, fonts, logos and footers are reused. Its own slides and text are dropped.</p>
        )}
        {!file && optional && designs.length > 0 && (
          <>
            <DesignPick designs={designs} value={own.name} color={own.color} onChange={(name) => onDesign(joinDesign(name, own.color))} />
            <MainColor value={own.color} onChange={(color) => onDesign(joinDesign(own.name, color))} />
            <TextPick base={{ ...picked, hint: 'From the design' }} {...letters} />
          </>
        )}
        {optional && saved}
      </div>
    </section>
  )
}

/* ------------------------------------------------------------------------------------------------
   Result sheet
------------------------------------------------------------------------------------------------ */
function Options({ opts, onOpts, styleKind, targetKind }) {
  const id = useId()
  const set = (k, v) => onOpts({ ...opts, [k]: v })
  const deck = targetKind === 'pptx'
  return (
    <details className="opts">
      <summary>Options</summary>
      <div className="opts-body">
        <div className="field">
          <span className="label" id={`${id}-out`}>
            Output
          </span>
          {styleKind ? (
            <p className="note" aria-labelledby={`${id}-out`}>
              Follows the style file ({styleKind === 'pptx' ? '.pptx' : '.docx'}).
            </p>
          ) : (
            <div className="seg seg-sm" role="radiogroup" aria-labelledby={`${id}-out`}>
              {[
                ['auto', 'Auto'],
                ['pptx', 'PowerPoint'],
                ['docx', 'Word'],
              ].map(([v, l]) => (
                <label key={v}>
                  <input
                    type="radio"
                    name={`${id}-output`}
                    value={v}
                    checked={opts.output === v}
                    onChange={() => set('output', v)}
                  />
                  <span>{l}</span>
                </label>
              ))}
            </div>
          )}
        </div>

        <label className="field">
          <span className="label">{deck ? 'Slides' : 'Sections'}</span>
          <input
            type="number"
            min="3"
            max="60"
            inputMode="numeric"
            placeholder="Chosen automatically"
            value={opts.slides}
            onChange={(e) => set('slides', e.target.value)}
          />
        </label>
        <label className="field">
          <span className="label">Language</span>
          <input
            type="text"
            maxLength={40}
            placeholder="Same as the report"
            value={opts.language}
            onChange={(e) => set('language', e.target.value)}
          />
        </label>
        <label className="field">
          <span className="label">Audience</span>
          <input
            type="text"
            maxLength={120}
            placeholder="For example: board members"
            value={opts.audience}
            onChange={(e) => set('audience', e.target.value)}
          />
        </label>

        <label className="check">
          <input type="checkbox" checked={opts.strictNumbers} onChange={(e) => set('strictNumbers', e.target.checked)} />
          <span>
            Match numbers exactly
            <small>Drops a statement if a number in it is missing from its quote.</small>
          </span>
        </label>
        <label className="check">
          <input type="checkbox" checked={opts.pictures} onChange={(e) => set('pictures', e.target.checked)} />
          <span>
            Use pictures from the report
            <small>Copies original pictures and captions next to matching facts.</small>
          </span>
        </label>
        <label className="check">
          <input type="checkbox" checked={opts.finance} onChange={(e) => set('finance', e.target.checked)} />
          <span>
            Slides for the main statements
            <small>Key numbers with their growth, profit statement, balance sheet and ratios, when it is an annual report.</small>
          </span>
        </label>
      </div>
    </details>
  )
}

/** extras: other files of the same job, [[format, what it is, file name]] */
export function OpenResult({ job, short, named, extras = [] }) {
  const [saved, setSaved] = useState('')
  const [chosen, setChosen] = useState('')
  const [error, setError] = useState('')
  const [waiting, setWaiting] = useState(false)
  const saving = useRef(false)
  const url = api.downloadUrl(job.id)
  const pdfUrl = api.downloadUrl(job.id, 'pdf')
  const download = async (e, from, filename) => {
    if (!canChooseFolder()) return // the link downloads the file
    e.preventDefault()
    if (saving.current) return
    saving.current = true
    setError('')
    setWaiting(from === pdfUrl)
    try {
      const name = await saveAs(from, filename)
      if (name) setChosen(name)
    } catch (err) {
      if (err.noDialog) window.location.assign(from)
      else setError(err.message)
    } finally {
      saving.current = false
      setWaiting(false)
    }
  }
  const pdfName = job.result.filename.replace(/\.\w+$/, '.pdf')
  const open = (folder) => {
    setError('')
    api
      .openResult(job.id, folder)
      .then((r) => setSaved(r.path))
      .catch((e) => setError(e.message))
  }
  return (
    <>
      <div className="row">
        <button type="button" className="btn primary" onClick={() => open(false)}>
          {named || (short || job.result.kind === 'pdf' ? 'Open' : `Open in ${kindName(job.result.kind)}`)}
        </button>
        <a className="btn ghost" href={url} download={job.result.filename} onClick={(e) => download(e, url, job.result.filename)}>
          <Download width={18} height={18} /> Download
        </a>
        {extras.map(([format, what, name]) => (
          <a key={format} className="btn ghost" href={api.downloadUrl(job.id, format)} download onClick={(e) => download(e, api.downloadUrl(job.id, format), name)}>
            {what}
          </a>
        ))}
        {!job.suit && !job.audit && !job.helper && <a className="btn ghost" href={pdfUrl} download={pdfName} onClick={(e) => download(e, pdfUrl, pdfName)} title="Save as PDF" data-busy={waiting || undefined}>
          PDF
        </a>}
      </div>
      {chosen && (
        <p className="note saved" role="status">
          Saved {chosen}
        </p>
      )}
      {saved && (
        <p className="note saved">
          Saved as {saved}{' '}
          <button type="button" className="link" onClick={() => open(true)}>
            Show in folder
          </button>
        </p>
      )}
      {error && (
        <p className="field-err" role="alert">
          {error}
        </p>
      )}
    </>
  )
}

export function Stats({ job, mode }) {
  const s = job.stats || {}
  if (job.suit) {
    const { tables, rows, sums, check, kind } = job.suit
    return (
      <ul className="stats">
        {tables > 0 && <li>{tables} {tables === 1 ? 'table' : 'tables'} with {rows} rows</li>}
        {kind === 'xlsx' && sums > 0 && <li>{sums} {sums === 1 ? 'total adds' : 'totals add'} up{job.suit.live ? ', written as formulas' : ''}</li>}
        {check > 0 && <li className="stat-check">{check} {check === 1 ? 'number does' : 'numbers do'} not add up. Please check</li>}
        <li>No AI used</li>
      </ul>
    )
  }
  const unit = job.result && job.result.kind === 'pptx' ? 'slides' : 'sections'
  if (mode === 'restyle') {
    return (
      <ul className="stats">
        <li>{s.sections ?? 0} sections converted</li>
        <li>No AI used</li>
      </ul>
    )
  }
  const removed = s.statements_removed ?? 0
  return (
    <ul className="stats">
      {s.slides != null && <li>{s.slides} {unit}</li>}
      {s.statements_kept != null && <li>{s.statements_kept} statements kept, each tied to a quote</li>}
      {s.statements_own > 0 && <li>{s.statements_own} {s.statements_own === 1 ? 'line' : 'lines'} of your own</li>}
      {s.pictures > 0 && <li>{s.pictures} {s.pictures === 1 ? 'picture' : 'pictures'} from the report</li>}
      {s.tables > 0 && <li>{s.tables} {s.tables === 1 ? 'table' : 'tables'} from the report</li>}
      {removed > 0 && <Removed count={removed} items={job.removed} />}
    </ul>
  )
}

const REASONS = {
  number: 'A number in it is not in the quoted sentence.',
  quote: 'The report has no sentence like this.',
}

function Removed({ count, items }) {
  const text = `${count} removed because the report did not support them`
  if (!items || items.length === 0) return <li>{text}</li>
  return (
    <li>
      <details className="removed">
        <summary>{text}</summary>
        <ul>
          {items.map((it, k) => (
            <li key={k}>
              <span translate="no">{it.text}</span>
              <span className="src-page"> {REASONS[it.reason]}</span>
            </li>
          ))}
        </ul>
      </details>
    </li>
  )
}

function Sources({ sources }) {
  if (!sources || sources.length === 0) return null
  return (
    <details className="opts sources">
      <summary>Check the sources</summary>
      <div className="opts-body">
        {sources.map((s, i) => (
          <section key={i}>
            <h3 translate="no">{s.title}</h3>
            <ul>
              {s.items.map((it, k) => (
                <li key={k}>
                  <span translate="no">{it.text}</span>
                  {it.quote && <q translate="no">{it.quote}</q>}
                  {(it.file || it.page) && (
                    <span className="src-page">
                      {' '}
                      {it.file}
                      {it.page ? ` Page ${it.page}` : ''}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </details>
  )
}

export function ResultSheet({
  mode,
  style,
  theme,
  opts,
  onOpts,
  targetKind,
  engineText,
  blocker,
  onOpenSettings,
  starting,
  startError,
  job,
  onGenerate,
  onCancel,
  onReset,
}) {
  const id = useId()
  const summarize = mode === 'summarize'
  const cta = summarize ? `Generate ${targetKind === 'pptx' ? 'presentation' : 'Word document'}` : 'Restyle document'
  const doneText = summarize ? `${targetKind === 'pptx' ? 'Presentation' : 'Word document'} generated` : 'Document restyled'
  const ingText = summarize ? 'Generating' : 'Restyling'

  const status = job ? job.status : starting ? 'queued' : 'idle'
  const running = status === 'queued' || status === 'running'
  const tint = primaryOf(theme)
  const tintStyle = tint ? { '--tint': tint, '--on-tint': readableOn(tint) } : undefined
  const pct = Math.round(((job && job.progress) || 0) * 100)
  const styleKind = style ? targetKind : null

  return (
    <section className="sheet" data-role="result" data-status={status} style={tintStyle} aria-labelledby={`${id}-h`}>
      <h2 className="tab" id={`${id}-h`}>
        Result
      </h2>
      <div className="sheet-body">
        {status === 'idle' && (
          <>
            <dl className="facts facts-wide">
              <div>
                <dt>Output</dt>
                <dd>{kindName(targetKind)} (.{targetKind})</dd>
              </div>
              <div>
                <dt>Style</dt>
                <dd>{style ? style.name : 'Own design'}</dd>
              </div>
              <div>
                <dt>AI</dt>
                <dd>{summarize ? engineText || 'Not set up' : 'Not used'}</dd>
              </div>
            </dl>

            {summarize && <Options opts={opts} onOpts={onOpts} styleKind={styleKind} targetKind={targetKind} />}

            <div className="cta">
              <button type="button" className="btn primary" disabled={!!blocker || starting} onClick={onGenerate}>
                {cta}
              </button>
              {blocker && (
                <p className="reason">
                  {blocker.text}
                  {blocker.action && (
                    <>
                      {' '}
                      <button type="button" className="link" onClick={onOpenSettings}>
                        {blocker.action}
                      </button>
                    </>
                  )}
                </p>
              )}
            </div>
            {startError && (
              <p className="notice" data-tone="error" role="alert">
                <Alert width={16} height={16} />
                <span>{startError}</span>
              </p>
            )}
          </>
        )}

        {running && (
          <div className="run" role="status" aria-live="polite">
            <p className="run-title">{ingText}</p>
            <div className="bar" aria-hidden="true">
              <span style={{ width: `${Math.max(pct, 4)}%` }} />
            </div>
            <p className="run-msg">
              {(job && job.message) || 'Starting'}
              {pct > 0 && <span className="run-pct"> {pct}%</span>}
            </p>
            {job && job.slow && (
              <p className="notice" data-tone="warn">
                <span>{job.slow}</span>
              </p>
            )}
            <button type="button" className="btn ghost" onClick={onCancel}>
              Cancel
            </button>
          </div>
        )}

        {status === 'done' && job.result && (
          <div className="done" aria-live="polite">
            <p className="done-title">
              <Check width={18} height={18} /> {doneText}
            </p>
            <p className="done-file" translate="no">
              {job.result.filename}
            </p>
            <p className="chip-meta">
              {kindName(job.result.kind)}, {bytes(job.result.size)}
            </p>
            <OpenResult key={`${job.id}-${job.version}`} job={job} />
            <Stats job={job} mode={mode} />
            <Sources sources={job.sources} />
            {job.warnings && job.warnings.length > 0 && (
              <div className="notice" data-tone="warn">
                <Alert width={16} height={16} />
                <ul>
                  {job.warnings.map((w, i) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              </div>
            )}
            <button type="button" className="link" onClick={onReset}>
              Start over with the same files
            </button>
          </div>
        )}

        {status === 'error' && (
          <div className="done" role="alert">
            <p className="notice" data-tone="error">
              <Alert width={16} height={16} />
              <span>{job.error || 'Something went wrong.'}</span>
            </p>
            <div className="row">
              <button type="button" className="btn ghost" onClick={onReset}>
                Back
              </button>
              {summarize && (
                <button type="button" className="btn ghost" onClick={onOpenSettings}>
                  Open settings
                </button>
              )}
            </div>
          </div>
        )}

        {status === 'cancelled' && (
          <div className="done">
            <p className="note">Cancelled. Nothing was saved.</p>
            <button type="button" className="btn ghost" onClick={onReset}>
              Back
            </button>
          </div>
        )}
      </div>
    </section>
  )
}
