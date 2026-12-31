export function bytes(n) {
  if (n == null) return ''
  if (n < 1024) return `${n} B`
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB`
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(n < 10 * 1024 ** 2 ? 1 : 0)} MB`
  return `${(n / 1024 ** 3).toFixed(1)} GB`
}

export const extOf = (name = '') => {
  const i = name.lastIndexOf('.')
  return i < 0 ? '' : name.slice(i).toLowerCase()
}

export const PICTURE_EXTS = ['.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp', '.webp'] // scans and photos
export const SOURCE_EXTS = ['.pdf', '.docx', '.pptx', '.txt', '.md', '.markdown', '.html', '.htm', '.j2', '.jinja', '.jinja2', '.xlsx', '.xlsm', '.csv', ...PICTURE_EXTS]
export const CONVERT_EXTS = ['.docx', '.xlsx', '.xlsm', '.csv', '.pdf', '.pptx', '.html', '.htm', '.txt', '.md', '.markdown', ...PICTURE_EXTS]

export const MAIL_EXTS = ['.eml', '.msg']
export const ALL_EXTS = [...SOURCE_EXTS, '.xml', ...MAIL_EXTS] // bank statements and electronic invoices come as XML
export const STAMP_EXTS = ['.pdf', '.docx', '.xlsx', '.xlsm', '.pptx', ...PICTURE_EXTS] // what has pages
export const SWAP_EXTS = ['.docx', '.xlsx', '.xlsm', '.csv', '.pptx', '.txt', '.md'] // the same change in many files
export const BOOK_EXTS = ['.xlsx', '.xlsm', '.csv'] // these can only become a PDF
export const SAME_EXTS = ['.docx', '.pptx', '.xlsx', '.xlsm'] // Office can save these as PDF as they are
export const STYLE_EXTS = ['.pptx', '.potx', '.docx', '.dotx']
export const JINJA_EXTS = ['.j2', '.jinja', '.jinja2']

/** The text field an event comes from. Radio buttons are inputs too, but nobody writes in them. */
export const writingIn = (target) => (target.closest ? target.closest('textarea, input:not([type=radio], [type=checkbox], [type=color], [type=file])') : null)

/** "report 2.jpg" comes before "report 10.jpg". */
export const byName = (a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' })

/** The one presentation among reports. It is meant as an example for the slides. */
export const deckAmong = (files) => {
  const decks = files.filter((f) => ['.pptx', '.potx'].includes(extOf(f.name)))
  return decks.length === 1 && files.length > 1 ? decks[0] : null
}

export const isAllowed = (file, exts) => exts.includes(extOf(file?.name))

const KIND_NAMES = {
  pptx: 'PowerPoint',
  docx: 'Word',
  xlsx: 'Excel',
  pdf: 'PDF',
}
export const kindName = (kind) => KIND_NAMES[kind] || kind

/** The output type a style file produces. */
export const kindOfStyle = (file) => {
  const e = extOf(file?.name)
  if (e === '.pptx' || e === '.potx') return 'pptx'
  if (e === '.docx' || e === '.dotx') return 'docx'
  return null
}

export function basename(name = '') {
  const i = name.lastIndexOf('.')
  return i > 0 ? name.slice(0, i) : name
}

/** "A:\Models\x.gguf" -> "x.gguf" (also handles /) */
export function fileNameOf(path = '') {
  const clean = path.trim().replace(/^"+|"+$/g, '')
  return clean.split(/[\\/]/).filter(Boolean).pop() || ''
}
