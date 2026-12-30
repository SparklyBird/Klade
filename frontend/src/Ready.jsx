import { useRef, useState } from 'react'
import { CheckChoices, CompareChoices } from './Asked.jsx'
import { CONVERT_EXTS, bytes } from './format.js'
import { Alert, Close, Page, Swap } from './Icons.jsx'
import { DropZone } from './Sheets.jsx'

/** A file that was chosen, and what Klade thinks it is. */
function Given({ file, about, onDrop }) {
  return (
    <div className="start-file">
      <Page width={24} height={24} />
      <span className="slot-name">
        <span className="start-name" translate="no">{file.name}</span>
        <span className="chip-meta">
          {bytes(file.size)}
          {about && <span className="start-kind">{about}</span>}
        </span>
      </span>
      <button type="button" className="icon-btn" onClick={onDrop} aria-label={`Remove ${file.name}`} title="Remove">
        <Close width={16} height={16} />
      </button>
    </div>
  )
}

/** A place for one file. */
function Slot({ name, file, title, hint, about, onFile }) {
  return (
    <div className="slot">
      <h2>{name}</h2>
      {file ? (
        <Given file={file} about={about} onDrop={() => onFile(null)} />
      ) : (
        <DropZone exts={CONVERT_EXTS} onFile={onFile} title={title} hint={hint} row />
      )}
    </div>
  )
}

/** What comes out, with the numbers of the example. */
function CheckSample() {
  const rows = [
    ['Inventories', '9,120'],
    ['Trade receivables', '21,430'],
    ['Cash', '46,900'],
    ['Total current assets', '74,750'],
  ]
  return (
    <div className="sample" aria-hidden="true">
      <table>
        <tbody>
          {rows.map(([a, b], i) => (
            <tr key={a} data-mark={i === 3 || undefined}>
              <td>{a}</td>
              <td className="num">{b}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="sample-says">
        <b>A total does not add up</b>
        <span>The rows above add up to 77,450. The report says 74,750. Difference 2,700.</span>
      </div>
    </div>
  )
}

function CompareSample() {
  const rows = [
    ['Total current assets', '77,450', '74,750', '-2,700', 'less'],
    ['Customers', '19,830', '19,380', '-450', 'less'],
  ]
  return (
    <div className="sample" aria-hidden="true">
      <table>
        <tbody>
          {rows.map(([a, b, c, d, sign]) => (
            <tr key={a}>
              <td>{a}</td>
              <td className="num">{b}</td>
              <td className="num">{c}</td>
              <td className="num" data-sign={sign}>
                {d}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>
        On average <mark>5</mark> <mark>6</mark> people worked for the company in 2025.
      </p>
    </div>
  )
}

/** The page of "Check" and "Compare" before it starts: the files, what to look for, and what comes out of it. */
export default function Ready({ only, id, over, files, onFiles, add, onMore, list, has, several, pasting, paste, older, onOlder, asked, onAsked, about, ai, starting, onStart, onExample, problem }) {
  const check = only === 'check'
  const [late, setLate] = useState(false) // the only file so far is the newer one
  const both = useRef(null)
  const [first, second] = files.length === 1 && late ? [null, files[0]] : files
  const put = (a, b) => {
    setLate(!a && !!b)
    onFiles([a, b].filter(Boolean))
  }
  const missing = check
    ? !has
      ? pasting
        ? 'Paste the text first.'
        : 'Add a file first.'
      : asked.rules.length + asked.gone.length + asked.there.length || (ai.ready && asked.closer) || older
        ? ''
        : 'Choose what to look for.'
    : files.length !== 2
      ? files.length > 2
        ? 'Only two files can be compared.'
        : files.length
          ? 'Add the other file.'
          : 'Add both files.'
      : asked.numbers || asked.texts
        ? ''
        : 'Choose what to compare.'
  return (
    <section className="start ready" data-over={over || undefined} data-one={only} aria-labelledby={`${id}-h`}>
      <h1 id={`${id}-h`}>{check ? 'Check a report for mistakes' : 'Compare two files'}</h1>
      <div className="ready-in">
        <div className="ready-main">
          {check ? (
            <div className="slots">
              <div className="slot" data-wide={pasting || several || undefined}>
                <h2>{several ? 'The reports' : 'The report'}</h2>
                {pasting || several ? (
                  list
                ) : has ? (
                  <>
                    <Given file={files[0]} about={about(files[0])} onDrop={() => onFiles([])} />
                    <button type="button" className="link start-link" onClick={onMore}>
                      Add another file
                    </button>
                  </>
                ) : (
                  <>
                    <DropZone exts={CONVERT_EXTS} onFiles={add} title="Drop the report here" hint="Word, PDF, Excel, a scan or a photo. One file or several." row />
                    {paste}
                  </>
                )}
              </div>
              {!pasting && !several && <Slot name="Last year’s report (optional)" file={older} about={about(older)} onFile={onOlder} title="Drop last year’s report here" hint="Last year’s amounts are checked against it, and sentences nobody updated are found." />}
            </div>
          ) : files.length > 2 ? (
            list
          ) : (
            <div className="slots" data-swap="">
              <Slot name="Before" file={first} about={about(first)} onFile={(f) => put(f, second)} title="Drop the older file here" hint="Last year’s report, or the draft." />
              <button type="button" className="icon-btn slots-swap" disabled={!files.length} onClick={() => put(second, first)} aria-label="Swap the files" title="Swap the files">
                <Swap width={18} height={18} />
              </button>
              <Slot name="After" file={second} about={about(second)} onFile={(f) => put(first, f)} title="Drop the newer file here" hint="This year’s report, or the final version." />
            </div>
          )}
          {!check && !files.length && (
            <button type="button" className="link start-link" onClick={() => both.current.click()}>
              Choose both files at once
            </button>
          )}
          <input ref={both} className="vh" type="file" multiple tabIndex={-1} aria-hidden="true" accept={CONVERT_EXTS.join(',')} onChange={(e) => (add(e.target.files), (e.target.value = ''))} />
          <h2 className="ready-ask">{check ? 'What should Klade look for?' : 'What should be compared?'}</h2>
          {check ? <CheckChoices value={asked} onChange={onAsked} ai={ai} /> : <CompareChoices value={asked} onChange={onAsked} />}
          <div className="row start-go">
            <button type="button" className="btn primary" disabled={!!missing || starting} onClick={onStart}>
              {check ? 'Check now' : 'Compare now'}
            </button>
            {missing && <span className="reason">{missing}</span>}
          </div>
          {problem && (
            <p className="notice" data-tone="error" role="alert">
              <Alert width={16} height={16} />
              <span>{problem}</span>
            </p>
          )}
        </div>
        <aside className="ready-side" aria-label="What you get">
          <h2>What you get</h2>
          {check ? <CheckSample /> : <CompareSample />}
          <p>
            {check
              ? 'A list of every place, marked on its page. In a Word file you can correct it here, or take the file with a comment at every place.'
              : 'Every changed amount and sentence side by side, and an Excel workbook with all of it. Of two years also how much every amount has grown.'}
          </p>
          <p>{check ? 'Klade compares what the report says itself. It cannot know whether a number is true.' : 'Your files stay as they are.'}</p>
          {onExample && !files.length && !pasting && (
            <button type="button" className="btn ghost" disabled={starting} onClick={onExample}>
              Try it with an example
            </button>
          )}
        </aside>
      </div>
    </section>
  )
}
