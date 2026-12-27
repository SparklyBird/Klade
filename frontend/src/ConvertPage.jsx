import { useId } from 'react'
import { RunView } from './CheckView.jsx'
import { Alert, Close, Page } from './Icons.jsx'
import { LAYOUTS, PAPERS, Seg, TEXTS, TableArt } from './LookSheet.jsx'
import MainColor, { joinDesign, splitDesign } from './MainColor.jsx'
import SavedStyles from './SavedStyles.jsx'
import { DropZone, FileChip } from './Sheets.jsx'
import { CONVERT_EXTS, bytes } from './format.js'

/** How the workbook or the PDF looks: all looks in one row, the rest below them. */
export function LookPanel({ suit, onSuit, looks, example, exampleLook, onExample, keepsLook, isBook, job, inert }) {
  const id = useId()
  const own = splitDesign(suit.look)
  const same = suit.kind === 'pdf' && suit.paper === 'same' && keepsLook
  if (same)
    return (
      <p className="note">
        {isBook
          ? 'Excel saves the PDF, so it looks like your file. Wide sheets are made to fit the page. Without Excel, LibreOffice does it.'
          : 'Word saves the PDF, so it looks exactly like the document. Without Word, LibreOffice does it.'}
      </p>
    )
  return (
    <div className="look-panel" inert={inert}>
      {example ? (
        <div className="look-example">
          <FileChip file={example} onClear={() => onExample(null)} />
          {exampleLook && <TableArt look={exampleLook} />}
          <p className="note">
            {exampleLook ? (
              <>
                Colors, font and lines are copied from this file: {exampleLook.font} {exampleLook.size}. Its content is not used.
              </>
            ) : (
              'Its colors, font and lines are copied. Its content is not used.'
            )}
          </p>
        </div>
      ) : (
        <fieldset className="designs">
          <legend>Pick a look</legend>
          <div className="designs-grid look-row">
            {looks.map((l) => (
              <label key={l.id}>
                <input type="radio" name={`${id}-look`} checked={(own.name || 'word') === l.id} onChange={() => onSuit({ look: joinDesign(l.id, own.color) })} />
                <TableArt look={l} />
                <span className="design-name">{l.name}</span>
              </label>
            ))}
          </div>
        </fieldset>
      )}
      <div className="look-more">
        {!example && <MainColor value={own.color} onChange={(color) => onSuit({ look: joinDesign(own.name || 'word', color) })} />}
        <SavedStyles
          kind="sheets"
          current={{ options: { look: suit.look, layout: suit.layout, live: suit.live, text: suit.text }, file: example, job }}
          onUse={(s, file) => onSuit({ ...s.options, saved: s.id }, file)}
        />
        {!example && <DropZone exts={['.xlsx', '.xlsm']} onFile={onExample} row title="Or drop an Excel file to copy its look" hint="Its content is not used." />}
      </div>
      <div className="look-more look-rows">
        <Seg label="Lines of text" value={suit.text} onChange={(text) => onSuit({ text })} options={TEXTS} />
        {suit.kind === 'xlsx' && (
          <>
            <Seg label="Tables" value={suit.layout} onChange={(layout) => onSuit({ layout })} options={LAYOUTS} />
            <label className="check">
              <input type="checkbox" checked={suit.live} onChange={(e) => onSuit({ live: e.target.checked })} />
              <span>
                Totals as formulas
                <small>Only where the numbers of the document add up. Others stay as written and are marked.</small>
              </span>
            </label>
          </>
        )}
      </div>
    </div>
  )
}

/** Excel or PDF, before there is a result. The button stands beside the choice, so nobody has to scroll for it. */
export default function ConvertPage({ file, onFile, text, onText, pasting, onPasting, blocker, starting, startError, job, onGenerate, onCancel, onReset, ...look }) {
  const id = useId()
  const { suit, onSuit, isBook, keepsLook } = look
  if (job || starting) return <RunView job={job} running="Converting" failure="That did not work" onReset={onReset} onCancel={onCancel} onRetry={onGenerate} />
  return (
    <section className="start convert-page" aria-labelledby={`${id}-h`}>
      <h1 id={`${id}-h`}>Make an Excel or PDF file</h1>
      {pasting ? (
        <div className="start-paste">
          <textarea value={text} onChange={(e) => onText(e.target.value)} placeholder="Paste the text here" aria-label="Text" rows={6} autoFocus />
          <button type="button" className="link" onClick={() => onPasting(false)}>
            Use a file instead
          </button>
        </div>
      ) : file ? (
        <div className="start-file">
          <Page width={26} height={26} />
          <span className="start-name" translate="no">
            {file.name}
          </span>
          <span className="chip-meta">{bytes(file.size)}</span>
          <button type="button" className="icon-btn" onClick={() => onFile(null)} aria-label={`Remove ${file.name}`} title="Remove">
            <Close width={16} height={16} />
          </button>
        </div>
      ) : (
        <>
          <DropZone exts={CONVERT_EXTS} onFile={onFile} row title="Drop the document here" hint="Word or Excel. PDF, scans, photos, PowerPoint, CSV and text work too." />
          <button type="button" className="link start-link" onClick={() => onPasting(true)}>
            Paste text instead
          </button>
        </>
      )}
      <div className="convert-bar">
        <div className="seg" role="radiogroup" aria-label="Kind of file">
          {[
            ['xlsx', 'Excel'],
            ['pdf', 'PDF'],
          ].map(([kind, name]) => (
            <label key={kind} title={isBook && kind === 'xlsx' ? 'Your file is Excel already' : undefined}>
              <input type="radio" name={`${id}-kind`} checked={suit.kind === kind} disabled={isBook && kind === 'xlsx'} onChange={() => onSuit({ kind })} />
              <span>{name}</span>
            </label>
          ))}
        </div>
        {suit.kind === 'pdf' && keepsLook && (
          <div className="seg" role="radiogroup" aria-label="Look">
            {PAPERS.map(([paper, name]) => (
              <label key={paper}>
                <input type="radio" name={`${id}-paper`} checked={suit.paper === paper} onChange={() => onSuit({ paper })} />
                <span>{name}</span>
              </label>
            ))}
          </div>
        )}
        <button type="button" className="btn primary" disabled={!!blocker} onClick={onGenerate}>
          {suit.kind === 'pdf' ? 'Make PDF' : 'Make Excel workbook'}
        </button>
        {blocker && <span className="reason">{blocker.text}</span>}
      </div>
      <LookPanel {...look} />
      <p className="note">This works without AI, on this computer.</p>
      {startError && (
        <p className="notice" data-tone="error" role="alert">
          <Alert width={16} height={16} />
          <span>{startError}</span>
        </p>
      )}
    </section>
  )
}
