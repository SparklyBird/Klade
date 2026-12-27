import { useId } from 'react'
import { Check, ChevronDown, Close, Page } from './Icons.jsx'
import MainColor, { joinDesign, splitDesign } from './MainColor.jsx'
import { DESIGN_NAMES, DesignArt, OpenResult, SlideArt, Swatches, stripes } from './Sheets.jsx'

function Pick({ name, title, checked, onChange, children }) {
  return (
    <label title={title}>
      <input type="radio" name={name} checked={checked} onChange={onChange} aria-label={title} />
      {children}
    </label>
  )
}

/** The three sheets as one row, so the slides get the space once they are made. */
export default function SlimBoard({ job, sourceName, style, theme, designs, design, onDesign, follow, onFollow, onStyle, saved, inert, onExpand, onReset }) {
  const id = useId()
  const own = splitDesign(design)
  const looks = (style && theme && theme.looks) || []
  const warnings = (job.warnings || []).length
  return (
    <div className="slim">
      <section className="slim-part" data-role="source" aria-label="Report">
        <Page width={18} height={18} />
        <span className="slim-name" title={sourceName}>
          {sourceName || 'Report'}
        </span>
        <button type="button" className="link" onClick={onReset}>
          Start over
        </button>
      </section>
      <span className="op" aria-hidden="true">
        +
      </span>
      <section className="slim-part slim-style" data-role="style" aria-label="Style" inert={inert}>
        {style ? (
          <>
            <span className="slim-name" translate="no" title={style.name}>
              {style.name}
            </span>
            <button type="button" className="icon-btn" onClick={() => onStyle(null)} aria-label={`Remove ${style.name}`} title="Use a built-in design">
              <Close width={14} height={14} />
            </button>
          </>
        ) : null}
        <div className="slim-looks" role="radiogroup" aria-label={style ? 'Slide to follow' : 'Design'} style={{ '--n': (style ? looks.length : designs.length) + 1 }}>
          {style && looks.length === 0 && theme && <Swatches theme={theme} />}
          {!style && (
            <Pick name={id} title="Match topic" checked={own.name === ''} onChange={() => onDesign(joinDesign('', own.color))}>
              <span className="design-auto" style={own.color ? { background: stripes(designs.map((d) => d.colors[2])) } : undefined} />
            </Pick>
          )}
          {!style &&
            designs.map((d) => (
              <Pick key={d.id} name={id} title={DESIGN_NAMES[d.id] || d.id} checked={own.name === d.id} onChange={() => onDesign(joinDesign(d.id, own.color))}>
                <DesignArt id={d.id} colors={d.colors} />
              </Pick>
            ))}
          {looks.map((l) => (
            <Pick key={l.slide} name={id} title={`Like slide ${l.slide}`} checked={(follow || String(theme.follows)) === String(l.slide)} onChange={() => onFollow(String(l.slide))}>
              <SlideArt look={l} />
            </Pick>
          ))}
          {looks.length > 0 && (
            <Pick name={id} title="All in turn" checked={follow === 'mix'} onChange={() => onFollow('mix')}>
              <span className="design-auto" style={{ background: stripes(looks.map((l) => l.accents[0])) }} />
            </Pick>
          )}
        </div>
        {!style && designs.length > 0 && <MainColor short value={own.color} onChange={(color) => onDesign(joinDesign(own.name, color))} />}
        {saved}
      </section>
      <span className="op" aria-hidden="true">
        =
      </span>
      <section className="slim-part slim-result" data-role="result" aria-label="Result">
        <OpenResult key={`${job.id}-${job.version}`} job={job} short />
      </section>
      <button type="button" className="btn ghost slim-more" onClick={onExpand} title="Fonts, sizes, sources and notes">
        {warnings > 0 ? (
          <span className="slim-badge" title={job.warnings.join('\n')}>
            {warnings}
          </span>
        ) : (
          <Check width={16} height={16} />
        )}
        All settings <ChevronDown width={16} height={16} />
      </button>
    </div>
  )
}
