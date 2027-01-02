// The window in Latvian and Russian. The code is written in English; every text is looked up when it is shown, see
// jsx-runtime.js. That includes the messages of the server, so those need no translation of their own.
//
// texts.json: English -> [Latvian, Russian]. In the English text {n} stands for a number, {x} for anything, {t} for something
// that is translated itself, and "|" separates texts with the same translation. Where the form depends on {n}, the
// translation is a list: one and more in Latvian, one, few and many in Russian.
import texts from './texts.json'

export const LANGUAGES = [
  ['en', 'English'],
  ['lv', 'Latviešu'],
  ['ru', 'Русский'],
]
const KEY = 'klade.lang'

function chosen() {
  try {
    const kept = localStorage.getItem(KEY)
    return LANGUAGES.some(([id]) => id === kept) ? kept : 'en'
  } catch {
    return 'en'
  }
}

let now = chosen()
let known = new Map()
document.documentElement.lang = now

export const language = () => now
/** For dates and numbers. English stays with the settings of the computer. */
export const locale = () => (now === 'en' ? undefined : now)

export function setLanguage(id) {
  now = id
  known = new Map()
  document.documentElement.lang = id
  try {
    localStorage.setItem(KEY, id)
  } catch {
    /* it is used until the window is closed */
  }
}

const exact = new Map()
const patterns = []
const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
for (const [keys, words] of Object.entries(texts)) {
  for (const key of keys.split('|')) {
    if (!key.includes('{')) {
      exact.set(key, words)
      continue
    }
    const names = []
    const source = key.split(/(\{\w+\})/).map((part) => {
      if (!/^\{\w+\}$/.test(part)) return escape(part)
      names.push(part.slice(1, -1))
      return part[1] === 'n' ? '(-?\\d[\\d.,\\u00a0]*(?: \\d{3})*)' : '(.+?)'
    })
    patterns.push({ names, find: new RegExp(`^${source.join('')}$`, 's'), words, size: key.replace(/\{\w+\}/g, '').length })
  }
}
patterns.sort((a, b) => b.size - a.size)

function form(n) {
  const v = Math.abs(parseFloat(String(n).replace(/[\u00a0\s]/g, '').replace(',', '.')))
  const [ten, hundred] = [v % 10, v % 100]
  if (now === 'lv') return ten === 1 && hundred !== 11 ? 0 : 1
  if (!Number.isInteger(v)) return 1
  return ten === 1 && hundred !== 11 ? 0 : ten >= 2 && ten <= 4 && (hundred < 12 || hundred > 14) ? 1 : 2
}

function filled(words, values) {
  const own = words[now === 'lv' ? 0 : 1]
  const text = Array.isArray(own) ? own[Math.min(form(values.n), own.length - 1)] : own
  return text.replace(/\{(\w+)\}/g, (_, name) => (name[0] === 't' ? translated(values[name]) : values[name]))
}

/** While developing: window.untranslated = new Set() collects the texts that texts.json does not have. */
function missed(text) {
  window.untranslated?.add(text)
  return text
}

function look(text) {
  const words = exact.get(text)
  if (words) return filled(words, {})
  for (const p of patterns) {
    const m = p.find.exec(text)
    if (m) return filled(p.words, Object.fromEntries(p.names.map((name, i) => [name, m[i + 1]])))
  }
  const file = /^([^\n]{1,200}\.[A-Za-z0-9]{2,5}): (.+)$/s.exec(text) // of several files: "Report.docx: One total ..."
  if (file) {
    const rest = look(file[2])
    if (rest !== null) return `${file[1]}: ${rest}`
  }
  if (/^[^.!?]*[a-z]\.$/.test(text)) {
    const plain = look(text.slice(0, -1)) // a list of short texts that ends like a sentence
    return plain === null ? null : `${plain}.`
  }
  // several messages in one, or a list of short ones
  for (const [cut, glue] of [['\n', '\n'], [/(?<=[.!?]) (?=[A-Z"\d])/, ' '], [', ', ', ']]) {
    const parts = text.split(cut)
    if (parts.length < 2) continue
    const done = parts.map((part) => (/[A-Za-z]{2}/.test(part) ? look(part.trim()) : part))
    if (glue === ', ' ? done.every((d) => d !== null) : done.some((d) => d !== null)) {
      return done.map((d, i) => d ?? missed(parts[i])).join(glue)
    }
  }
  return null
}

/** The text in the chosen language. What is not known stays as it is. */
export function translated(text) {
  if (now === 'en' || !text || !/[A-Za-z]{2}/.test(text)) return text
  if (!known.has(text)) {
    const [, before, middle, after] = /^(\s*)(.*?)(\s*)$/s.exec(text)
    const found = look(middle)
    if (known.size > 20000) known = new Map()
    known.set(text, found === null ? missed(text) : before + found + after)
  }
  return known.get(text)
}
