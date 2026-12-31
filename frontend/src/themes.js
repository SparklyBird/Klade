import { api } from './api.js'
import { language } from './i18n.js'

// How the app itself looks. The colors are in styles.css, one block for each name.
export const THEMES = [
  { id: 'auto', name: 'Like Windows' },
  { id: 'bright', name: 'Light', desk: '#dcdbd8', paper: '#f1f0ee', ink: '#1e1e1d', mark: '#17785a' },
  { id: 'white', name: 'Soft white', desk: '#ebebe9', paper: '#f9f9f8', ink: '#1e1e1d', mark: '#17785a' },
  { id: 'paper', name: 'Sand', desk: '#d6d1c8', paper: '#ebe7e0', ink: '#26231e', mark: '#17785a' },
  { id: 'mint', name: 'Gray', desk: '#b9b9b6', paper: '#d3d3d0', ink: '#161615', mark: '#11644a' },
  { id: 'dim', name: 'Dim', desk: '#2b2b2a', paper: '#383837', ink: '#efeeec', mark: '#1f8a68' },
  { id: 'graphite', name: 'Graphite', desk: '#151515', paper: '#202020', ink: '#ebeae8', mark: '#1f8a68' },
  { id: 'dark', name: 'Dark', desk: '#0e151c', paper: '#17212b', ink: '#e7edf3', mark: '#1f8a68' },
  { id: 'black', name: 'Black', desk: '#000000', paper: '#0c0c0d', ink: '#ededee', mark: '#1f8a68' },
  { id: 'violet', name: 'Violet', desk: '#141022', paper: '#201a33', ink: '#ece8f7', mark: '#7a5be0' },
  { id: 'forest', name: 'Forest', desk: '#0b1510', paper: '#14241b', ink: '#e4efe8', mark: '#2f9460' },
  { id: 'contrast', name: 'High contrast', desk: '#000000', paper: '#000000', ink: '#ffffff', mark: '#ffe04a' },
]

const KEY = 'klade.theme'
const night = window.matchMedia('(prefers-color-scheme: dark)')

export function savedTheme() {
  try {
    const id = localStorage.getItem(KEY)
    return THEMES.some((t) => t.id === id) ? id : 'auto'
  } catch {
    return 'auto'
  }
}

export const shownTheme = (id) => (id === 'auto' ? (night.matches ? 'dark' : 'bright') : id)

export function applyTheme(id) {
  document.documentElement.dataset.theme = shownTheme(id)
  tellLook()
}

const LOOK = { back: '--desk', ink: '--ink', soft: '--ink-2', line: '--rule', bar: '--result' }

/** The small window that comes before this one at the next start looks the same, and speaks the same language. */
export function tellLook() {
  const css = getComputedStyle(document.documentElement)
  const colors = Object.fromEntries(Object.entries(LOOK).map(([k, name]) => [k, css.getPropertyValue(name).trim().replace(/^#(.)(.)(.)$/, '#$1$1$2$2$3$3')]))
  if (Object.values(colors).every((c) => /^#[0-9a-f]{6}$/i.test(c))) api.look({ ...colors, lang: language() }).catch(() => {})
}

export function saveTheme(id) {
  applyTheme(id)
  try {
    localStorage.setItem(KEY, id)
  } catch {
    /* it just won't be remembered */
  }
}

night.addEventListener('change', () => applyTheme(savedTheme()))
