// "Save as" with the real Explorer dialog. The browser remembers the last folder for this id, also after a
// restart, so the next file only needs Enter. Without the dialog (Firefox, Safari) it is a normal download.
import { translated } from './i18n.js'

const TYPES = {
  pptx: ['PowerPoint presentation', 'application/vnd.openxmlformats-officedocument.presentationml.presentation'],
  pdf: ['PDF', 'application/pdf'],
  xlsx: ['Excel workbook', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'],
  zip: ['ZIP folder', 'application/zip'],
  ics: ['Calendar file', 'text/calendar'],
  txt: ['Text file', 'text/plain'],
  md: ['Text file', 'text/markdown'],
  docx: ['Word document', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'],
}

const res404 = (reason) => !reason || reason === 'Result not ready'

export const canChooseFolder = () => typeof window.showSaveFilePicker === 'function'

/** Resolves to the saved name, or to '' when the dialog was cancelled. */
export async function saveAs(url, filename) {
  const ext = filename.split('.').pop().toLowerCase()
  const [description, mime] = TYPES[ext] || ['File', 'application/octet-stream']
  let file
  try {
    file = await window.showSaveFilePicker({
      id: 'klade-results',
      startIn: 'documents', // only the first time
      suggestedName: filename,
      types: [{ description: translated(description), accept: { [mime]: ['.' + ext] } }],
    })
  } catch (e) {
    if (e.name === 'AbortError') return ''
    throw Object.assign(new Error('The save dialog did not open.'), { noDialog: true })
  }
  let out
  try {
    const res = await fetch(url)
    if (!res.ok) throw Object.assign(new Error('gone'), { reason: ((await res.json().catch(() => null)) || {}).detail })
    out = await file.createWritable()
    await out.write(await res.blob())
    await out.close()
  } catch (e) {
    if (out) await out.abort().catch(() => {})
    throw new Error(
      e.message === 'gone'
        ? (res404(e.reason) ? 'Klade no longer has this file. Generate it again.' : e.reason)
        : `Could not save ${file.name}. If it is open in another program, close it there and try again.`,
    )
  }
  return file.name
}
