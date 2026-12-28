/** A chart of the workbook, near enough to how Excel draws it. Sheets are always white, so it has its own colors. */
const INK = '#4B5563'
const nice = (span) => {
  const raw = span / 4 || 1
  const ten = 10 ** Math.floor(Math.log10(raw))
  return ten * ([1, 2, 2.5, 5, 10].find((k) => k * ten >= raw * 0.999) || 10)
}
const short = (v, percent) => {
  if (percent) return `${+(v * 100).toFixed(1)}%`
  const a = Math.abs(v)
  return a >= 1e6 ? `${+(v / 1e6).toFixed(2)}M` : a >= 1e4 ? `${+(v / 1e3).toFixed(1)}k` : `${+v.toFixed(2)}`
}
const cut = (t, n) => (t.length > n ? `${t.slice(0, Math.max(1, n - 1))}…` : t)

function Legend({ names, colors, x, y, down }) {
  let at = x
  return names.map((name, i) => {
    const place = down ? [x, y + i * 18] : [at, y]
    at += 26 + cut(name, 26).length * 6.2
    return (
      <g key={i}>
        <rect x={place[0]} y={place[1] - 8} width="9" height="9" rx="2" fill={`#${colors[i % colors.length]}`} />
        <text translate="no" x={place[0] + 14} y={place[1]}>
          {cut(name, down ? 30 : 26)}
        </text>
      </g>
    )
  })
}

function Pie({ d, wide, high }) {
  const values = d.series[0].values.map((v) => Math.max(0, v || 0))
  const sum = values.reduce((a, b) => a + b, 0) || 1
  const r = Math.min(high / 2 - 18, wide * 0.27)
  const [cx, cy] = [r + 26, high / 2]
  let from = -Math.PI / 2
  return (
    <>
      {values.map((v, i) => {
        const to = from + (v / sum) * 2 * Math.PI
        const spot = (a, k = 1) => `${cx + r * k * Math.cos(a)} ${cy + r * k * Math.sin(a)}`
        const whole = v / sum > 0.9999
        const path = whole ? `M ${cx - r} ${cy} a ${r} ${r} 0 1 0 ${2 * r} 0 a ${r} ${r} 0 1 0 ${-2 * r} 0` : `M ${cx} ${cy} L ${spot(from)} A ${r} ${r} 0 ${to - from > Math.PI ? 1 : 0} 1 ${spot(to)} Z`
        const [tx, ty] = spot((from + to) / 2, 0.66).split(' ')
        from = to
        return (
          <g key={i}>
            <path d={path} fill={`#${d.colors[i % d.colors.length]}`} stroke="#fff" strokeWidth="1.5">
              <title translate="no">{`${d.labels[i]}: ${d.series[0].texts[i]}`}</title>
            </path>
            {v / sum > 0.05 && (
              <text translate="no" x={tx} y={+ty + 4} textAnchor="middle" fill="#fff" fontWeight="700">
                {Math.round((100 * v) / sum)}%
              </text>
            )}
          </g>
        )
      })}
      <Legend names={d.labels.slice(0, Math.floor(high / 18) - 1)} colors={d.colors} x={cx + r + 34} y={Math.max(20, cy - Math.min(d.labels.length, Math.floor(high / 18) - 1) * 9 + 8)} down />
    </>
  )
}

function Axes({ d, wide, high }) {
  const { type, labels, series, colors } = d
  const level = type === 'bar'
  const percent = series[0].texts.some((t) => t.endsWith('%'))
  const all = series.flatMap((s) => s.values).filter((v) => v !== null)
  const step = nice(Math.max(0, ...all) - Math.min(0, ...all))
  const low = Math.floor(Math.min(0, ...all) / step) * step
  const top = Math.ceil(Math.max(0, ...all) / step) * step || step
  const legend = series.length > 1
  const names = level ? Math.min(wide * 0.34, 14 + 6.1 * Math.max(...labels.map((t) => Math.min(t.length, 30)))) : 46
  const box = { x: level ? names : 52, y: 14, w: wide - (level ? names : 52) - 24, h: high - 14 - (legend ? 52 : 34) }
  const across = (v) => ((v - low) / (top - low)) * (level ? box.w : box.h)
  const slot = (level ? box.h : box.w) / labels.length
  const thick = Math.min(46, (slot * 0.66) / series.length)
  const ticks = [...Array(Math.round((top - low) / step) + 1).keys()].map((i) => low + i * step)
  const every = Math.ceil(labels.length / Math.max(1, Math.floor(level ? box.h / 14 : box.w / 44)))
  const letters = Math.max(4, Math.floor((slot * every) / 6.1))
  const below = level && series.some((s) => s.values.some((v) => v < 0)) // there the numbers would stand on the names
  const said = !below && labels.length * series.length <= (level || series.length === 1 ? 14 : 8) && type !== 'line'
  return (
    <>
      {ticks.map((v) => {
        const at = across(v)
        return (
          <g key={v}>
            {level ? <line x1={box.x + at} x2={box.x + at} y1={box.y} y2={box.y + box.h} stroke={v === 0 ? '#AEB5BF' : '#E3E6EB'} /> : <line x1={box.x} x2={box.x + box.w} y1={box.y + box.h - at} y2={box.y + box.h - at} stroke={v === 0 ? '#AEB5BF' : '#E3E6EB'} />}
            <text translate="no" x={level ? box.x + at : box.x - 7} y={level ? box.y + box.h + 16 : box.y + box.h - at + 4} textAnchor={level ? 'middle' : 'end'}>
              {short(v, percent)}
            </text>
          </g>
        )
      })}
      {labels.map((t, i) =>
        i % every ? null : (
          <text translate="no" key={i} x={level ? box.x - 8 : box.x + slot * (i + 0.5)} y={level ? box.y + slot * (i + 0.5) + 4 : box.y + box.h + 16} textAnchor={level ? 'end' : 'middle'}>
            {cut(t, level ? 30 : letters)}
            <title translate="no">{t}</title>
          </text>
        ),
      )}
      {series.map((s, k) => {
        const fill = `#${colors[k % colors.length]}`
        if (type === 'line') {
          const spots = s.values.map((v, i) => v !== null && [box.x + slot * (i + 0.5), box.y + box.h - across(v)])
          return (
            <g key={k}>
              <path d={spots.map((p, i) => p && `${i && spots[i - 1] ? 'L' : 'M'} ${p[0]} ${p[1]}`).filter(Boolean).join(' ')} fill="none" stroke={fill} strokeWidth="2.25" />
              {spots.map((p, i) => p && (
                <circle key={i} cx={p[0]} cy={p[1]} r="3" fill={fill}>
                  <title translate="no">{`${labels[i]}, ${s.name}: ${s.texts[i]}`}</title>
                </circle>
              ))}
            </g>
          )
        }
        return s.values.map((v, i) => {
          if (v === null) return null
          const start = (level ? box.y : box.x) + slot * (i + 0.5) + thick * (k - series.length / 2)
          const [a, b] = [across(Math.min(0, v)), across(Math.max(0, v))]
          return (
            <g key={`${k} ${i}`}>
              <rect x={level ? box.x + a : start + 0.75} y={level ? start + 0.75 : box.y + box.h - b} width={level ? Math.max(1, b - a) : thick - 1.5} height={level ? thick - 1.5 : Math.max(1, b - a)} fill={fill}>
                <title translate="no">{`${labels[i]}, ${s.name}: ${s.texts[i]}`}</title>
              </rect>
              {said && (
                <text translate="no" x={level ? box.x + b + 5 : start + thick / 2} y={level ? start + thick / 2 + 4 : box.y + box.h - b - 5} textAnchor={level ? 'start' : 'middle'} fontSize="10">
                  {s.texts[i]}
                </text>
              )}
            </g>
          )
        })
      })}
      {legend && <Legend names={series.map((s) => s.name)} colors={colors} x={box.x} y={high - 12} />}
    </>
  )
}

export default function SheetChart({ data, wide, high }) {
  const Kind = data.type === 'pie' ? Pie : Axes
  return (
    <svg className="sheet-chart" viewBox={`0 0 ${wide} ${high}`} width={wide} height={high} role="img" aria-label={data.series.map((s) => s.name).join(', ')} fill={INK} fontSize="11" translate="no">
      <rect x="0.5" y="0.5" width={wide - 1} height={high - 1} fill="#fff" stroke="#D7DBE1" />
      <Kind d={data} wide={wide} high={high} />
    </svg>
  )
}
