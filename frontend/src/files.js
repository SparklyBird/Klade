// Files for the chat. A web page never learns where a file lies, so for files copied in Explorer the server
// asks the Windows clipboard itself and reads them from their place.
import { api } from './api.js'

const PATHS = /^\s*"?(?:[a-z]:[\\/]|\\\\[^\\]+\\|file:\/\/\/|\/)[^"\n]+"?\s*(?:\n\s*"?(?:[a-z]:[\\/]|\\\\[^\\]+\\|file:\/\/\/|\/)[^"\n]+"?\s*)*$/i
const LONG = 1500

const join = (parts) => ({ files: parts.flatMap((p) => p.files), errors: parts.flatMap((p) => p.errors) })

const send = async (file) => {
  try {
    return await api.sendFile(file)
  } catch (e) {
    return { files: [], errors: [e.message] }
  }
}

/** Dropped files and screenshots: their bytes go to Klade's own server on this computer. */
export const takeCopies = async (list) => join(await Promise.all([...list].slice(0, 8).map(send)))

/**
 * What a paste event brings. Null when it is plain text that belongs into the message.
 * Otherwise a promise of { files, errors, text }: text is what should go into the message after all.
 */
export function readPaste(event) {
  const files = [...event.clipboardData.files] // only there while the event runs
  const text = event.clipboardData.getData('text/plain')
  if (text.trim()) {
    const lines = text.trim().split(/\r?\n/)
    if (PATHS.test(text.trim())) {
      return api.filesFromText(text).then((r) => (r.files.length || r.errors.length ? r : { ...r, text }))
    }
    if (lines.length > 1 && lines.every((l) => l.includes('\t'))) return takeCopies([new File([text], 'Pasted cells.csv')])
    if (text.length > LONG) return takeCopies([new File([text], 'Pasted text.txt')])
    return null
  }
  if (!files.length) return null
  return api.filesFromClipboard().then((r) => (r.files.length || r.errors.length ? r : takeCopies(files)))
}

const SHEETS = /\.(xlsx|xlsm|csv)$/i
const DECKS = /\.(pptx|potx)$/i

/** Wishes that fit the newest file. A space at the end means that the user goes on writing. */
export function wishesFor(files, opened, converting) {
  const f = files[files.length - 1]
  if (!f) return []
  if (converting) return SHEETS.test(f.name) ? ['Make it look like this file'] : []
  const there = opened > 1 ? `on slide ${opened}` : 'on slide '
  if (f.kind === 'image') {
    return [`Put this picture ${there}`, 'Use it as logo on every slide', 'Use the colors of this picture', 'What does this picture show?']
  }
  if (DECKS.test(f.name)) return ['Give the slides the look of this file', 'Add a slide with its main points']
  if (SHEETS.test(f.name)) return ['Make a slide with this table', `Show this table ${there}`]
  return ['Add a slide with its main points', 'What does this file say about ']
}
