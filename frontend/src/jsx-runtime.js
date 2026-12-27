// Every element of the window goes through here (see vite.config.js), so its texts can be translated in one place. An
// element with translate="no" shows something of the user: names, slides, cells. That stays as it is.
import { Fragment, jsx as make, jsxs as makeAll } from 'react/jsx-runtime'
import { language, translated } from './i18n.js'

const SAID = ['title', 'aria-label', 'placeholder', 'alt']
const plain = (c) => typeof c === 'string' || typeof c === 'number'
const empty = (c) => c === null || c === undefined || typeof c === 'boolean'

/** Neighbouring texts are one sentence: {n} files. */
function said(children) {
  if (typeof children === 'string') return translated(children)
  if (!Array.isArray(children) || !children.some((c) => typeof c === 'string')) return children
  const out = []
  let run = []
  const close = () => {
    if (run.some((c) => typeof c === 'string')) out.push(translated(run.join('')))
    else out.push(...run)
    run = []
  }
  for (const c of children) {
    if (plain(c)) run.push(c)
    else if (!empty(c)) {
      close()
      out.push(c)
    }
  }
  close()
  return out
}

function props(type, given) {
  if (language() === 'en' || (typeof type !== 'string' && type !== Fragment) || given.translate === 'no') return given
  let next = given
  for (const name of SAID) {
    const value = given[name]
    if (typeof value !== 'string') continue
    const text = translated(value)
    if (text !== value) next = { ...next, [name]: text }
  }
  const children = said(given.children)
  return children === given.children ? next : { ...next, children }
}

export { Fragment }
export const jsx = (type, given, key) => make(type, props(type, given), key)
export const jsxs = (type, given, key) => {
  const next = props(type, given)
  return (Array.isArray(next.children) ? makeAll : make)(type, next, key)
}
/** while developing */
export const jsxDEV = (type, given, key, many) => (many ? jsxs : jsx)(type, given, key)
