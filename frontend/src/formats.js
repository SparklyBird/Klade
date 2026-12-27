// Fonts, sizes and colors chosen by hand: { all: { title: { font, size, ... } }, cover: {...}, '3': {...} }.
// Numbers are sections of the plan, so a choice stays with its slide when the look or the slide count changes.

export const PARTS = {
  title: { name: 'Title', limits: [10, 80], start: 28 },
  text: { name: 'Text', limits: [8, 44], start: 18 },
  number: { name: 'Numbers', limits: [12, 96], start: 48 },
  table: { name: 'Table', limits: [6, 32], start: 14, fill: 'Header' },
  chart: { name: 'Chart', limits: [6, 32], start: 13, fill: 'Bars' },
  caption: { name: 'Caption', limits: [6, 32], start: 12 },
}

const empty = (v) => v === null || v === undefined || v === ''

function prune(formats) {
  const out = {}
  for (const [key, parts] of Object.entries(formats)) {
    const kept = {}
    for (const [part, f] of Object.entries(parts)) {
      const set = Object.fromEntries(Object.entries(f).filter(([, v]) => !empty(v)))
      if (Object.keys(set).length) kept[part] = set
    }
    if (Object.keys(kept).length) out[key] = kept
  }
  return out
}

/** A change for all slides also replaces what single slides had there. */
export function setFormat(formats, key, part, change) {
  const next = { ...formats, [key]: { ...formats[key], [part]: { ...(formats[key] || {})[part], ...change } } }
  if (key === 'all') {
    for (const k of Object.keys(formats)) {
      if (k === 'all' || !formats[k][part]) continue
      const own = { ...formats[k][part] }
      Object.keys(change).forEach((name) => delete own[name])
      next[k] = { ...formats[k], [part]: own }
    }
  }
  return prune(next)
}

export const dropFormat = (formats, key) => prune({ ...formats, [key]: {} })

/** What was chosen for a part of one slide, its own choice before the one for all slides. */
export const chosenFormat = (formats, key, part) => ({ ...(formats.all || {})[part], ...(formats[key] || {})[part] })

export const forAllSlides = (formats) => (formats.all ? { all: formats.all } : {})
