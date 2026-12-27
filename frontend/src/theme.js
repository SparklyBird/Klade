// Reads the colour and font theme out of a .pptx/.potx/.docx/.dotx in the browser.
// Used only for the preview swatches. The real styling happens in the Python service.
import JSZip from 'jszip'

const ORDER = ['accent1', 'accent2', 'accent3', 'accent4', 'accent5', 'accent6']

function pickColor(el) {
  if (!el) return null
  const child = el.firstElementChild
  if (!child) return null
  const v = child.getAttribute('val')
  const last = child.getAttribute('lastClr')
  const hex = /^[0-9a-fA-F]{6}$/.test(v || '') ? v : /^[0-9a-fA-F]{6}$/.test(last || '') ? last : null
  return hex ? `#${hex.toUpperCase()}` : null
}

function find(doc, local) {
  // namespace-agnostic lookup: <a:accent1>, <a:dk2> ...
  return doc.getElementsByTagNameNS('*', local)[0] || null
}

export function luminance(hex) {
  const n = parseInt(hex.slice(1), 16)
  const ch = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((c) => {
    const s = c / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]
}

export function contrast(a, b) {
  const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p)
  return (x + 0.05) / (y + 0.05)
}

/** Text colour (white or near-black) that reads best on `hex`. */
export function readableOn(hex) {
  return contrast(hex, '#FFFFFF') >= contrast(hex, '#06090D') ? '#FFFFFF' : '#06090D'
}

export async function readStyle(file) {
  try {
    const zip = await JSZip.loadAsync(file)
    const names = Object.keys(zip.files)
    const isPpt = names.some((n) => n.startsWith('ppt/'))
    const themePath = names.find((n) => /^(ppt|word)\/theme\/theme1\.xml$/.test(n))
    const info = {
      kind: isPpt ? 'pptx' : 'docx',
      accents: [],
      dark: null,
      light: null,
      major: '',
      minor: '',
      layouts: names.filter((n) => /^ppt\/slideLayouts\/slideLayout\d+\.xml$/.test(n)).length,
      slides: names.filter((n) => /^ppt\/slides\/slide\d+\.xml$/.test(n)).length,
    }
    if (!themePath) return info
    const xml = await zip.file(themePath).async('string')
    const doc = new DOMParser().parseFromString(xml, 'application/xml')
    if (doc.getElementsByTagName('parsererror').length) return info
    info.accents = ORDER.map((k) => pickColor(find(doc, k))).filter(Boolean)
    info.dark = pickColor(find(doc, 'dk2')) || pickColor(find(doc, 'dk1'))
    info.light = pickColor(find(doc, 'lt2')) || pickColor(find(doc, 'lt1'))
    const face = (tag) => {
      const f = find(doc, tag)
      const latin = f && f.getElementsByTagNameNS('*', 'latin')[0]
      return latin ? latin.getAttribute('typeface') || '' : ''
    }
    info.major = face('majorFont')
    info.minor = face('minorFont')
    return info
  } catch {
    return null
  }
}

/** The colour that stands for this style: first accent that is neither near-white nor near-black. */
export function primaryOf(info) {
  if (!info) return null
  const pool = [...info.accents, info.dark].filter(Boolean)
  return pool.find((c) => luminance(c) > 0.04 && luminance(c) < 0.7) || pool[0] || null
}
