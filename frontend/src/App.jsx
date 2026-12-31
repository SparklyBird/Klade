import { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import Chat from './Chat.jsx'
import { ChevronDown, Gear, Mark, Speech } from './Icons.jsx'
import { CHECK, CHECK_ALL, COMPARE } from './Asked.jsx'
import Recent from './Recent.jsx'
import Start, { ART } from './Start.jsx'
import CheckView from './CheckView.jsx'
import Helpers, { HELPERS } from './Helpers.jsx'
import Popover from './Popover.jsx'
import CompareView from './CompareView.jsx'
import BatchView from './BatchView.jsx'
import OcrNeed from './OcrNeed.jsx'
import SavedStyles from './SavedStyles.jsx'
import { splitDesign } from './MainColor.jsx'
import { SlimSuit } from './LookSheet.jsx'
import ConvertPage, { LookPanel } from './ConvertPage.jsx'
import SheetPreview from './SheetPreview.jsx'
import { ResultSheet, SourceSheet, Stats, StyleSheet } from './Sheets.jsx'
import { Steps } from './Say.jsx'
import Search from './Search.jsx'
import SlideStrip from './SlideStrip.jsx'
import SlimBoard from './SlimBoard.jsx'
import SettingsDialog from './SettingsDialog.jsx'
import { BOOK_EXTS, CONVERT_EXTS, JINJA_EXTS, PICTURE_EXTS, SAME_EXTS, byName, deckAmong, extOf, isAllowed, fileNameOf, kindOfStyle, writingIn } from './format.js'
import { PARTS, dropFormat, forAllSlides, setFormat } from './formats.js'
import ThemeMenu from './ThemeMenu.jsx'
import LanguageMenu from './LanguageMenu.jsx'
import { language, setLanguage } from './i18n.js'
import { readStyle } from './theme.js'
import { tellLook } from './themes.js'

const MODES = [
  { id: 'summarize', label: 'Slides' },
  { id: 'convert', label: 'Excel or PDF' },
  { id: 'check', label: 'Check' },
  { id: 'compare', label: 'Compare' },
  { id: 'restyle', label: 'Another look' },
]

const LEDE = {
  summarize: 'Turns a long report into slides. Every bullet is matched to a quote in your report.',
  restyle: 'Moves a document into the look of another file. No AI is used.',
  check: 'Finds totals, amounts, years and page numbers that do not agree with each other. On request the AI reads the text for contradictions, too.',
  compare: 'Finds what changed between two files, and whether last year’s amounts are the same in both. No AI is used.',
  convert: 'Turns Word, scans and photos into Excel, and all of them into PDF. This works without AI, on this computer.',
}

const DEFAULT_OPTS = {
  output: 'auto',
  slides: '',
  language: '',
  audience: '',
  strictNumbers: true,
  pictures: true,
  finance: true,
  design: '',
  follow: '',
  formats: {},
}

const APART = ['balance', 'invoices', 'paid', 'pages', 'match', 'receipts', 'accounts', 'names', 'join', 'stamp'] // several photos are several documents here
const DEFAULT_WISH = { request: '', task: '', language: 'English', output: 'docx' } // for the helpers
const DEFAULT_SUIT = { kind: 'xlsx', paper: 'same', look: 'word', layout: 'one', live: true, text: '' }
const KEPT = ['look', 'layout', 'live', 'text'] // of the last workbook, for the next time

function readPref(key, fallback) {
  try {
    return localStorage.getItem(key) || fallback
  } catch {
    return fallback
  }
}

function readSuit() {
  try {
    const kept = JSON.parse(readPref('klade.suit', '{}'))
    if (!kept.original && kept.look === 'slate') delete kept.look // chosen before there was "Original", when it was the first one
    return Object.fromEntries(KEPT.filter((k) => typeof kept[k] === typeof DEFAULT_SUIT[k]).map((k) => [k, kept[k]]))
  } catch {
    return {}
  }
}

/** What was looked for the last time. Words belong to one report, so they are not kept. */
function readAsked() {
  let kept = {}
  try {
    kept = JSON.parse(readPref('klade.asked', '{}')) || {}
  } catch {
    /* then as in the beginning */
  }
  const { rules, rounding } = kept.check || {}
  return {
    check: { ...CHECK, ...(Array.isArray(rules) && { rules: CHECK_ALL.filter((r) => rules.includes(r)) }), ...([1, 2, 5, 10].includes(rounding) && { rounding }) },
    compare: { ...COMPARE, ...Object.fromEntries(Object.entries(kept.compare || {}).filter(([k, v]) => typeof v === typeof COMPARE[k] && k !== 'how')) },
  }
}

function writePref(key, value) {
  try {
    localStorage.setItem(key, value)
  } catch {
    /* storage can be blocked; the choice just won't persist */
  }
}

/** The server keeps example decks under this name, so each is sent only once. */
const keyOf = (file) => (file ? file.key || `${file.name}|${file.size}|${file.lastModified}` : '')

const WIDE = '(min-width: 1520px)' // from here the chat stands beside the slides

function useWide() {
  const [wide, setWide] = useState(() => window.matchMedia(WIDE).matches)
  useEffect(() => {
    const query = window.matchMedia(WIDE)
    const change = () => setWide(query.matches)
    query.addEventListener('change', change)
    return () => query.removeEventListener('change', change)
  }, [])
  return wide
}

const isLive = (job) => !!job && (job.status === 'queued' || job.status === 'running')

function engineOf(s) {
  if (!s) return { ready: false, label: '', detail: '', text: '' }
  if (s.mode === 'local') {
    const name = fileNameOf(s.modelPath)
    return name
      ? { ready: true, label: 'Local model', detail: name, text: `Local model, ${name}` }
      : { ready: false, label: 'Set up AI', detail: '', text: '' }
  }
  if (s.hasKey || s.baseUrl) {
    const label = s.providerLabel || 'Own server'
    return { ready: true, label, detail: s.model || '', text: s.model ? `${label}, ${s.model}` : label }
  }
  return { ready: false, label: 'Set up AI', detail: '', text: '' }
}

const CANCELLED = { status: 'cancelled', message: 'Cancelled', preview: 'none' }

export default function App() {
  const [mode, setMode] = useState(() => MODES.find((m) => m.id === readPref('klade.mode', 'summarize'))?.id || 'summarize')
  const [wish, setWish] = useState(DEFAULT_WISH) // what the user says to a helper before it starts
  const [lang, setLang] = useState(language) // every text is looked up again when it changes
  const [home, setHome] = useState(true) // the first page: a file goes in, then Klade asks what it should become
  const [source, setSource] = useState(null)
  const [others, setOthers] = useState([]) // more files: for one presentation, or one result each
  const [single, setSingle] = useState(true) // several pictures are the pages of one document
  const [batch, setBatch] = useState(null) // { door, items: [{ name, job, error }] }
  const [chain, setChain] = useState(null) // jobs one after the other: { steps, at, jobs: [ids], shown, status: run | done | stop, told, error }
  const [text, setText] = useState('')
  const [pasting, setPasting] = useState(false)
  const [data, setData] = useState(null)
  const [style, setStyle] = useState(null)
  const [theme, setTheme] = useState(null)
  const [themeLoading, setThemeLoading] = useState(false)
  const [opts, setOpts] = useState(DEFAULT_OPTS)

  const [suit, setSuit] = useState(() => ({ ...DEFAULT_SUIT, ...readSuit() })) // how a converted document looks
  const [sheetLooks, setSheetLooks] = useState([])
  const [example, setExample] = useState(null) // a workbook whose look is copied
  const [exampleLook, setExampleLook] = useState(null)
  const [asked, setAsked] = useState(readAsked) // what a check looks for, and how two files are compared
  const [older, setOlder] = useState(null) // last year's report, beside the one to check
  const [examples, setExamples] = useState({}) // files to try a job with

  const [designs, setDesigns] = useState([])
  const [fonts, setFonts] = useState([])

  const [settings, setSettings] = useState(null)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [backendError, setBackendError] = useState('')

  const [job, setJob] = useState(null)
  const [starting, setStarting] = useState(false)
  const [startError, setStartError] = useState('')
  const [lookError, setLookError] = useState('')
  const jobRef = useRef(null)
  jobRef.current = job
  const batchRef = useRef(null)
  batchRef.current = batch
  const chainRef = useRef(null)
  chainRef.current = chain
  const wantedLook = useRef(null)
  const files = useRef({}) // example decks by their key, for "Undo"
  const sent = useRef('') // job and example deck the server has already

  const [opened, setOpened] = useState(0) // the slide shown large, 0 = none
  const [part, setPart] = useState('title')
  const wide = useWide()
  const [chatOpen, setChatOpen] = useState(() => readPref('klade.chat', 'closed') === 'open') // as a drawer in a small window
  const [chatBeside, setChatBeside] = useState(() => readPref('klade.chat.beside', 'open') === 'open') // and beside the slides
  const [chatWidth, setChatWidth] = useState(() => Number(readPref('klade.chat.width', '0')) || 0)
  const [allOpen, setAllOpen] = useState(false) // the settings of a workbook, under its short row
  const [slim, setSlim] = useState(() => readPref('klade.slim', 'on') === 'on')
  const [editing, setEditing] = useState(0) // changes by hand that are on their way
  const lastEdit = useRef(Promise.resolve())
  const [chatError, setChatError] = useState('')

  /* ---- settings ------------------------------------------------------------------------------ */
  useEffect(() => {
    let live = true
    api
      .getSettings()
      .then((s) => live && setSettings(s))
      .catch((e) => live && setBackendError(e.message))
    api
      .fonts()
      .then((f) => live && setFonts(f))
      .catch(() => {})
    api
      .examples()
      .then((e) => live && setExamples(e))
      .catch(() => {})
    return () => {
      live = false
    }
  }, [])

  // the built-in designs in their own colors, or in the main color of the user
  const { color } = splitDesign(opts.design)
  useEffect(() => {
    let live = true
    api
      .designs(color)
      .then((d) => live && setDesigns(d))
      .catch(() => {})
    return () => {
      live = false
    }
  }, [color])

  /* ---- looks for workbooks -------------------------------------------------------------------- */
  const sheetColor = splitDesign(suit.look).color
  useEffect(() => {
    let live = true
    api
      .sheetLooks(sheetColor)
      .then((l) => live && setSheetLooks(l))
      .catch(() => {})
    return () => {
      live = false
    }
  }, [sheetColor])
  useEffect(() => {
    let live = true
    setExampleLook(null)
    if (!example || !example.slice) return undefined
    const form = new FormData()
    form.append('style', example)
    api
      .readSheetLook(form)
      .then((l) => live && setExampleLook(l))
      .catch((e) => live && setLookError(e.message))
    return () => {
      live = false
    }
  }, [example])
  // after "Undo" or a change in the chat
  useEffect(() => {
    const now = job && job.status === 'done' && job.suit
    if (!now) return
    const { kind, paper, look, layout, live, text = '' } = now
    setSuit((s) => ({ kind, paper, look, layout, live, text, saved: s.look === look ? s.saved : '' }))
    if (now.example !== keyOf(example)) setExample(now.example ? files.current[now.example] || { key: now.example, name: now.exampleName } : null)
  }, [job && job.id, job && job.status, job && job.version])

  /* ---- style theme preview ------------------------------------------------------------------- */
  useEffect(() => {
    let live = true
    setTheme(null)
    if (!style) {
      setThemeLoading(false)
      return undefined
    }
    setThemeLoading(true)
    const form = new FormData()
    form.append('style', style)
    Promise.all([readStyle(style), kindOfStyle(style) === 'pptx' ? api.readLook(form).catch(() => null) : null]).then(([own, look]) => {
      if (!live) return
      const t = own && look ? { ...own, ...look } : own
      setTheme(t)
      setThemeLoading(false)
    })
    return () => {
      live = false
    }
  }, [style])

  /* ---- polling ------------------------------------------------------------------------------- */
  // the slide pictures come a little after the file itself
  const liveId = isLive(job) || (job && (job.preview === 'working' || job.chatting || [job.helper, job.audit].some((x) => x && x.helping && x.helping.status === 'working'))) ? job.id : null
  useEffect(() => {
    if (!liveId) return undefined
    let stop = false
    const timer = setInterval(async () => {
      try {
        const next = await api.getJob(liveId)
        if (!stop) setJob((j) => (j && j.id === next.id && next.version < j.version ? j : next)) // never back to an older answer
      } catch (e) {
        if (!stop) setJob((j) => (j && j.id === liveId ? { ...j, ...(e.status === 404 && j.message === 'Cancelling' ? CANCELLED : { status: 'error', error: e.message }) } : j))
      }
    }, 700)
    return () => {
      stop = true
      clearInterval(timer)
    }
  }, [liveId])

  /* ---- several files, one result each ------------------------------------------------------------ */
  const waiting = !!batch && !job && batch.items.some((it) => it.job && (isLive(it.job) || it.job.preview === 'working'))
  useEffect(() => {
    if (!waiting) return undefined
    let stop = false
    const timer = setInterval(async () => {
      const live = batchRef.current ? batchRef.current.items.filter((it) => it.job && (isLive(it.job) || it.job.preview === 'working')) : []
      const news = await Promise.all(live.map((it) => api.getJob(it.job.id).catch((e) => ({ ...it.job, status: 'error', error: e.message, preview: 'none' }))))
      if (!stop) putJobs(news)
    }, 700)
    return () => {
      stop = true
      clearInterval(timer)
    }
  }, [waiting])
  function putJobs(news) {
    setBatch((b) => b && { ...b, items: b.items.map((it) => ({ ...it, job: news.find((n) => it.job && n.id === it.job.id && n.version >= it.job.version) || it.job })) })
  }

  /* ---- changes made by the chat or "Undo" ----------------------------------------------------- */
  useEffect(() => {
    const look = job && job.status === 'done' && job.look
    if (!look || wantedLook.current) return
    setOpts((o) => ({ ...o, design: look.design, follow: look.follow, formats: look.formats }))
    if (look.styleKey === keyOf(style)) return
    if (!look.styleKey || files.current[look.styleKey]) {
      setStyle(files.current[look.styleKey] || null)
      return
    }
    // attached in the chat, or used last time: the server has this example deck, the window does not
    const { id } = job
    setEditing((n) => n + 1)
    api
      .styleFile(id, look.styleKey)
      .then((file) => {
        if (!jobRef.current || jobRef.current.id !== id) return
        files.current[look.styleKey] = file
        sent.current = `${id} ${look.styleKey}`
        setStyle(file)
      })
      .catch((e) => setLookError(e.message))
      .finally(() => setEditing((n) => n - 1))
  }, [job && job.id, job && job.status, job && job.version])

  /* ---- helpers ------------------------------------------------------------------------------- */
  function discardResult() {
    const j = jobRef.current
    if (chainRef.current) {
      chainRef.current.jobs.forEach((id) => id !== (j && j.id) && api.cancelJob(id).catch(() => {}))
      chainRef.current = null
      setChain(null)
    }
    if (batchRef.current) {
      batchRef.current.items.forEach((it) => it.job && api.cancelJob(it.job.id).catch(() => {}))
      setBatch(null)
    }
    if (j && !isLive(j)) {
      api.cancelJob(j.id).catch(() => {})
      setJob(null)
      setOpened(0)
      setChatError('')
      setOpts((o) => ({ ...o, formats: forAllSlides(o.formats) })) // the next slides are other ones
    }
    setStartError('')
  }

  const edit = (setter) => (value) => {
    discardResult()
    setter(value)
  }

  /** The look of a workbook or PDF. When it is there already, it is made again at once. */
  function changeSuit(wish, file = example) {
    const next = { ...suit, saved: 'look' in wish || file !== example ? '' : suit.saved, ...wish }
    if (file && file.slice) files.current[keyOf(file)] = file
    setSuit(next)
    writePref('klade.suit', JSON.stringify({ ...Object.fromEntries(KEPT.map((k) => [k, next[k]])), original: true }))
    setExample(file)
    setLookError('')
    const j = jobRef.current
    const send = async (id, known) => {
      const key = keyOf(file)
      const form = new FormData()
      const { kind, ...options } = next
      form.append('options', JSON.stringify(options))
      form.append('kind', kind)
      form.append('style_key', key)
      if (key && file.slice && !known) form.append('style', file)
      return api.suit(id, form)
    }
    if (!j && batchRef.current) {
      const ids = batchRef.current.items.filter((it) => it.job && it.job.suit).map((it) => it.job.id)
      setEditing((n) => n + 1)
      lastEdit.current = lastEdit.current
        .then(async () => {
          for (const id of ids) putJobs([await send(id, false)])
        })
        .catch((e) => setLookError(e.message))
        .finally(() => setEditing((n) => n - 1))
      return
    }
    if (!j || j.status !== 'done' || !j.suit) {
      discardResult()
      return
    }
    change(async (id) => {
      const mark = `${id} ${keyOf(file)}`
      const view = await send(id, sent.current === mark)
      if (file) sent.current = mark
      return view
    })
  }

  /* Finished slides only need new clothes, not another run of the model. */
  function changeLook(change, file = style) {
    const next = { design: opts.design, follow: opts.follow, formats: opts.formats, ...change }
    if (file) files.current[keyOf(file)] = file
    setStyle(file)
    setOpts((o) => ({ ...o, ...next }))
    const j = jobRef.current
    if (!j || j.status !== 'done' || (mode !== 'summarize' && !change.formats)) {
      discardResult()
      return
    }
    const busy = wantedLook.current !== null
    wantedLook.current = { ...next, id: j.id, file }
    if (!busy) sendLook()
  }

  /* One request at a time. Whatever was clicked in the meantime is skipped, only the last wish counts. */
  async function sendLook() {
    const here = () => jobRef.current && jobRef.current.id === wanted.id
    let wanted = wantedLook.current
    setLookError('')
    setJob((j) => ({ ...j, preview: 'working' }))
    for (;;) {
      let view = null
      let error = ''
      const form = new FormData()
      form.append('design', wanted.design)
      form.append('follow', wanted.follow)
      form.append('formats', JSON.stringify(wanted.formats))
      const key = keyOf(wanted.file)
      form.append('style_key', key)
      if (wanted.file && sent.current !== `${wanted.id} ${key}`) form.append('style', wanted.file)
      try {
        view = await api.changeLook(wanted.id, form)
        sent.current = `${wanted.id} ${key}`
      } catch (e) {
        error = e.message
      }
      if (wantedLook.current === wanted) {
        wantedLook.current = null
        if (!here()) return
        setLookError(error)
        setJob((j) => view || { ...j, preview: j.slides ? 'ready' : 'none' })
        return
      }
      wanted = wantedLook.current
    }
  }

  function changeMode(next, again) {
    if (next === mode && !home && !again) return
    discardResult()
    setOlder(null)
    setHome(false)
    setOthers([])
    if (HELPERS[next]) {
      setWish(DEFAULT_WISH)
      setPasting(false)
      if (source && !isAllowed(source, HELPERS[next].exts)) setSource(null)
      setMode(next)
      return
    }
    if ((next === 'convert' || next === 'check' || next === 'compare') && source && !isAllowed(source, CONVERT_EXTS)) setSource(null)
    if (next === 'convert' && source && isAllowed(source, BOOK_EXTS)) setSuit((s) => ({ ...s, kind: 'pdf' }))
    setMode(next)
    writePref('klade.mode', next)
  }

  /** A wish of the chat that needs a new file: the same document and the same words, only the button is left to press. */
  function writeNew(request) {
    const output = job && job.suit ? job.suit.kind : 'docx'
    changeMode('write', true)
    setWish({ ...DEFAULT_WISH, request, output })
  }

  /** more: the other files, when several were chosen */
  function pickSource(file, more = []) {
    discardResult()
    setSource(file)
    setOthers(more)
    setData(null)
    if (file) setPasting(false)
    if (file) setSuit((s) => ({ ...s, paper: 'same', kind: isAllowed(file, BOOK_EXTS) ? 'pdf' : s.kind }))
  }

  function goHome() {
    discardResult()
    setOlder(null)
    setHome(true)
  }

  const chosen = source ? [source, ...others] : []
  const plain = { ...asked.check, rules: asked.check.rules.length ? asked.check.rules : CHECK_ALL, gone: [], there: [], closer: false }
  const joined = single && others.length > 0 && chosen.every((f) => PICTURE_EXTS.includes(extOf(f.name)))
  function pickFiles(list) {
    const pictures = list.length > 1 && list.every((f) => PICTURE_EXTS.includes(extOf(f.name)))
    const [first, ...more] = pictures ? [...list].sort(byName) : list
    pickSource(first || null, more)
  }

  /** What the files on the first page should become. Only slides and another look need more to be chosen first. several: one
      result for each file. other: the second file to compare. */
  function choose(door, several, other) {
    const next = { excel: 'convert', pdf: 'convert' }[door] || door
    if (next === 'bill' || next === 'find' || (next === 'hours' && !chosen.length)) return changeMode(next, true)
    if (!chosen.length && !(pasting && text.trim())) {
      // the job first, its files later
      changeMode(next)
      if (next === 'convert') setSuit((s) => ({ ...s, kind: door === 'pdf' ? 'pdf' : 'xlsx' }))
      return
    }
    if (several && (next === 'convert' || door === 'check')) {
      generateAll(door)
      return
    }
    if (HELPERS[next]) {
      const kinds = chosen.map((f) => BOOK_EXTS.includes(extOf(f.name)))
      setWish(DEFAULT_WISH)
      setHome(false)
      setMode(next)
      // the others have something to ask first
      if (['invoices', 'bank', 'pages', 'hide', 'back', 'dates', 'receipts', 'accounts', 'explain', 'contract', 'names', 'calc', 'pay', 'slips', 'balance', 'partners', 'word', 'swap', 'hours', 'join', 'stamp'].includes(next) || (['mail', 'digest', 'minutes'].includes(next) && engine.ready) || (next === 'paid' && chosen.length > 1) || (next === 'match' && chosen.length === 2) || (next === 'ask' && engine.ready) || (next === 'letters' && kinds.includes(true) && kinds.includes(false))) help(DEFAULT_WISH, next)
      return
    }
    if (other) setOthers([other])
    setHome(false)
    setMode(next)
    writePref('klade.mode', next)
    const deck = deckAmong(chosen)
    if (door === 'summarize' && deck && !style) {
      // a report and one presentation: the presentation is how it should look
      const [first, ...more] = chosen.filter((f) => f !== deck)
      setSource(first)
      setOthers(more)
      changeLook({ follow: '', formats: {} }, deck)
      return
    }
    if (door === 'summarize' || door === 'restyle') return
    const wish = next === 'convert' ? { ...suit, kind: door === 'excel' ? 'xlsx' : 'pdf', paper: 'same' } : suit
    setSuit(wish)
    generate(next, wish, other ? [other] : others, home ? { check: plain } : {}) // the first page shows none of these
  }

  function askFor(part, value) {
    const next = { ...asked, [part]: value }
    setAsked(next)
    writePref('klade.asked', JSON.stringify({ ...next, check: { rules: next.check.rules, rounding: next.check.rounding } }))
  }

  /** The files of the example go in. A check or a comparison begins at once, the others show first what can be chosen. */
  async function tryExample(which) {
    if (which === 'find') return help({ ...DEFAULT_WISH, folder: examples.find[0], request: 'Blue Harbour' }, 'find')
    setStartError('')
    setStarting(true)
    try {
      const list = await Promise.all(examples[which].map((n) => api.exampleFile(n)))
      discardResult()
      setOlder(null)
      pickFiles(list)
      if (which === 'check' || which === 'compare') await generate(which, suit, list.slice(1), {}, false, list[0])
    } catch (e) {
      setStartError(e.message)
    } finally {
      setStarting(false)
    }
  }

  /* ---- derived state ------------------------------------------------------------------------- */
  const busy = starting || isLive(job) || (!!batch && batch.items.some((it) => !it.error && (!it.job || isLive(it.job)))) || (!!chain && chain.status === 'run')
  const chatting = !!job && !!job.chatting
  const engine = engineOf(settings)
  const hasSource = pasting ? text.trim().length > 0 : !!source
  const summarize = mode === 'summarize'
  const convert = mode === 'convert'
  const comparing = mode === 'compare'
  const helping = !!HELPERS[mode]
  const checking = mode === 'check' || comparing || helping // pages without the three sheets
  const inBatch = !!batch && !job
  const first = !batch && !(chain && !home) && (home || (checking && !helping && !job && !starting))
  const needsOcr = (job && job.status === 'error' && job.need === 'ocr') || (inBatch && batch.items.some((it) => it.job && it.job.need === 'ocr') && !waiting)
  const isBook = job && job.suit ? job.suit.book : !pasting && !!source && isAllowed(source, BOOK_EXTS)
  const keepsLook = !pasting && (!source || SAME_EXTS.includes(extOf(source.name)))
  const followed = theme && theme.looks && theme.looks.find((l) => String(l.slide) === opts.follow)
  const mixed = !!theme && !!theme.looks && theme.looks.length > 0 && opts.follow === 'mix'
  const shownTheme = theme && {
    ...theme,
    ...followed,
    hint: 'As in the example',
    ...(mixed && { turns: theme.looks, unknown: 'Per slide', major: '', minor: '', headingSize: null, bodySize: null }),
  }
  const deck = !!job && !helping && job.status === 'done' && !!job.result && job.result.kind === 'pptx'
  const sewn = !!job && job.status === 'done' && !!job.suit // a workbook or a PDF
  const compact = sewn || (deck && slim)
  const targetKind = convert ? suit.kind : style ? kindOfStyle(style) : opts.output === 'docx' && summarize ? 'docx' : 'pptx'

  const letters = {
    formats: opts.formats,
    fonts,
    onFormat: (key, part, change) => changeLook({ formats: setFormat(opts.formats, key, part, change) }),
    onReset: (key) => changeLook({ formats: dropFormat(opts.formats, key) }),
  }

  const ownStyles = (short) => (
    <SavedStyles
      short={short}
      kind="slides"
      current={{ options: { design: opts.design, follow: opts.follow, formats: forAllSlides(opts.formats) }, file: style, job: deck ? job.id : '' }}
      onUse={(s, file) => changeLook({ design: s.options.design || '', follow: s.options.follow || '', formats: s.options.formats || {} }, file)}
    />
  )

  let blocker = null
  if (!hasSource) {
    blocker = { text: summarize ? 'Add a report first.' : 'Add a file first.' }
  } else if (mode === 'restyle' && !style) {
    blocker = { text: 'Add a document to use as style.' }
  } else if (summarize && settings && !engine.ready) {
    blocker = {
      text: settings.mode === 'local' ? 'Set the path to your model.' : 'Add an API key.',
      action: 'Open settings',
    }
  }

  /* ---- actions ------------------------------------------------------------------------------- */
  /** Sends a file to the server and gives back the new job. */
  /** follow: the job whose result goes in, instead of a file */
  async function submit(file, more, as, wish, wordy = {}, follow = '') {
    const convert = as === 'convert'
    const quick = convert || as === 'check' || as === 'compare' || !!HELPERS[as]
    const form = new FormData()
    if (follow) form.append('follow', follow)
    else if (pasting) form.append('text', text)
    else if (file) form.append('source', file)
    more.forEach((f) => form.append('others', f))
    const like = convert ? example : quick ? null : style
    if (like && like.slice) form.append('style', like)
    form.append('style_key', keyOf(like))
    if (!pasting && file && data && JINJA_EXTS.includes(extOf(file.name))) form.append('data', data)
    const slides = parseInt(opts.slides, 10)
    form.append(
      'options',
      JSON.stringify({
        mode: as,
        output: convert ? wish.kind : quick ? 'auto' : opts.output,
        sheet: { look: wish.look, paper: wish.paper, layout: wish.layout, live: wish.live, text: wish.text, saved: wish.saved || '' },
        slides: Number.isFinite(slides) ? Math.min(60, Math.max(3, slides)) : null,
        language: opts.language.trim(),
        audience: opts.audience.trim(),
        strict_numbers: opts.strictNumbers,
        pictures: opts.pictures,
        finance: opts.finance,
        design: opts.design,
        follow: opts.follow,
        formats: opts.formats,
        joined: more.length > 0 && joined,
        check: asked.check,
        compare: asked.compare.numbers || asked.compare.texts ? asked.compare : COMPARE,
        helper: { window: language() }, // what the AI says about a file is said in the language of the window
        ...wordy,
      }),
    )
    const { id } = await api.createJob(form)
    return { id, status: 'queued', stage: 'queued', progress: 0, message: 'Starting', warnings: [], stats: {}, result: null, error: null, version: 0 }
  }

  /** Every file on its own, one after the other. */
  async function generateAll(door, list = chosen) {
    const as = door === 'check' ? 'check' : 'convert'
    const wish = as === 'convert' ? { ...suit, kind: door === 'excel' ? 'xlsx' : 'pdf', paper: 'same' } : suit
    setSuit(wish)
    setHome(false)
    setMode(as)
    setStartError('')
    setLookError('')
    setBatch({ door, items: list.map((f) => ({ name: f.name, job: null, error: '' })) })
    for (let i = 0; i < list.length; i++) {
      let news
      try {
        news = { job: await submit(list[i], [], as, wish, home ? { check: plain } : {}) }
      } catch (e) {
        news = { error: e.message }
      }
      if (!batchRef.current || batchRef.current.stopped) {
        if (news.job) api.cancelJob(news.job.id).catch(() => {})
        if (!batchRef.current) return
        news = { error: 'Stopped' }
      }
      setBatch((b) => b && { ...b, items: b.items.map((it, n) => (n === i ? { ...it, ...news } : it)) })
    }
  }
  function stopAll() {
    batchRef.current = { ...batchRef.current, stopped: true }
    setBatch(batchRef.current)
    batch.items.forEach((it) => it.job && isLive(it.job) && api.cancelJob(it.job.id).catch(() => {}))
  }
  function backToAll() {
    putJobs([jobRef.current])
    setJob(null)
    setLookError('')
  }

  /** alone: without the files that were chosen */
  async function generate(as = mode, wish = suit, more = others, wordy = {}, alone = false, file = source) {
    setStartError('')
    setStarting(true)
    try {
      const made = await submit(alone ? null : file, as === 'summarize' || as === 'compare' || joined || HELPERS[as] ? more : as === 'check' && older && file === source && !pasting ? [older] : [], as, wish, wordy)
      sent.current = `${made.id} ${keyOf(as === 'convert' ? example : style)}`
      setJob(made)
    } catch (e) {
      setStartError(e.message)
    } finally {
      setStarting(false)
    }
  }

  /** Starts a helper with what the user said to it. */
  function help(said, as = mode) {
    discardResult()
    setWish(said)
    generate(as, suit, as === 'write' || as === 'bill' || as === 'find' ? [] : others, { helper: { ...said, language: as === 'proof' && said.task === 'translate' ? said.language : ['digest', 'minutes'].includes(as) ? said.tongue || '' : '', window: language() }, ...(APART.includes(as) && { joined: false }) }, ['bill', 'find'].includes(as) || (['write', 'hours'].includes(as) && !source))
  }

  /* ---- one sentence, several jobs ------------------------------------------------------------- */
  const DIRECT = ['write', 'ask', 'form', 'mail', 'translate', 'proof', 'digest', 'swap', 'stamp', 'hours'] // these take the wish with them, the others hear it in their chat
  /** Starts step i with the files of the user, or with the result of the job before. */
  async function runStep(steps, i, jobs) {
    const s = steps[i]
    const as = { excel: 'convert', pdf: 'convert', translate: 'proof' }[s.job] || s.job
    const follow = i ? jobs[i - 1] : ''
    const wish = as === 'convert' ? { ...suit, kind: s.job === 'excel' ? 'xlsx' : 'pdf', paper: 'same' } : suit
    const said = { ...DEFAULT_WISH, language: ['translate', 'digest', 'minutes'].includes(s.job) ? s.language : '', task: s.job === 'translate' ? 'translate' : s.job === 'proof' ? 'proof' : '', request: DIRECT.includes(s.job) || s.job === 'calc' ? s.wish : '', output: s.kind || 'docx', window: language() }
    const wordy = { ...(HELPERS[as] && { helper: said }), ...(APART.includes(as) && { joined: false }), ...(as === 'summarize' && s.language && { language: s.language }), ...(as === 'check' && { check: plain }) }
    setHome(false)
    setMode(as)
    if (HELPERS[as]) setWish(said)
    if (as === 'convert') setSuit(wish)
    setStartError('')
    setLookError('')
    setOpened(0)
    setChatError('')
    setJob(null)
    setStarting(true)
    const now = { steps, at: i, jobs: jobs.slice(0, i), shown: i, status: 'run', told: '', error: '' }
    chainRef.current = now
    setChain(now)
    try {
      const none = as === 'bill' || (['write', 'hours'].includes(as) && !source && !follow)
      const made = await submit(none || follow ? null : source, none || follow ? [] : others, as, wish, wordy, follow)
      if (chainRef.current !== now) {
        api.cancelJob(made.id).catch(() => {})
        return
      }
      sent.current = `${made.id} ${keyOf(as === 'convert' ? example : style)}`
      setChain((chainRef.current = { ...now, jobs: [...now.jobs, made.id] }))
      setJob(made)
    } catch (e) {
      setChain((c) => c && { ...c, status: 'stop', error: e.message })
    } finally {
      setStarting(false)
    }
  }
  function runChain(steps) {
    discardResult()
    runStep(steps, 0, [])
  }
  // one step is ready: what was special about it is told to its chat, then the next one begins
  useEffect(() => {
    const c = chainRef.current
    if (!c || c.status !== 'run' || !job || job.id !== c.jobs[c.at] || c.told === 'sending') return
    if (job.status === 'error' || job.status === 'cancelled') {
      setChain((chainRef.current = { ...c, status: 'stop', error: '' }))
      return
    }
    if (job.status !== 'done' || job.chatting) return
    const s = c.steps[c.at]
    if (s.wish && !DIRECT.includes(s.job) && !(job.helper && job.helper.heard) && !c.told && !(HELPERS[mode] && HELPERS[mode].quiet)) {
      setChain((chainRef.current = { ...c, told: 'sending' }))
      ask(s.wish).finally(() => chainRef.current && setChain((chainRef.current = { ...chainRef.current, told: 'sent' })))
      return
    }
    if (c.at + 1 < c.steps.length) runStep(c.steps, c.at + 1, c.jobs)
    else setChain((chainRef.current = { ...c, status: 'done' }))
  }, [job, chain])
  async function showStep(i) {
    const c = chainRef.current
    try {
      const view = await api.getJob(c.jobs[i])
      setMode(view.mode)
      if (HELPERS[view.mode] && view.helper) setWish({ ...DEFAULT_WISH, ...view.helper.options })
      setOpened(0)
      setChatError('')
      setLookError('')
      setJob(view)
      setChain((chainRef.current = { ...c, shown: i }))
    } catch (e) {
      setLookError(e.message)
    }
  }
  /** After a change in an earlier step, or when a later one did not work. */
  function chainOn() {
    const c = chainRef.current
    c.jobs.slice(c.shown + 1).forEach((id) => api.cancelJob(id).catch(() => {}))
    const failed = c.status === 'stop' && c.shown === c.at && job && job.status !== 'done'
    runStep(c.steps, failed ? c.at : c.shown + 1, c.jobs)
  }
  function stopChain() {
    const c = chainRef.current
    setChain((chainRef.current = { ...c, status: 'stop' }))
    if (job && isLive(job)) cancel()
    else if (job && job.chatting) api.stopChat(job.id).catch(() => {})
  }

  /** Sends a command from the chat. False when it did not get through. */
  async function ask(text, given = []) {
    const j = jobRef.current
    setChatError('')
    try {
      await lastEdit.current
      setJob(await api.chat(j.id, { text, slide: opened || null, part: opened ? part : '', files: given.map((f) => f.id) }))
      return true
    } catch (e) {
      setChatError(e.message)
      return false
    }
  }

  /** One change by hand after the other. Each gets the numbers the slides have by then. */
  function change(send) {
    const j = jobRef.current
    if (!j || j.chatting) return
    setLookError('')
    setEditing((n) => n + 1)
    lastEdit.current = lastEdit.current
      .then(() => send(j.id))
      .then((view) => {
        if (jobRef.current && jobRef.current.id === j.id) setJob(view)
      })
      .catch((e) => setLookError(e.message))
      .finally(() => setEditing((n) => n - 1))
  }
  const editSlide = (action) => change((id) => api.edit(id, action))
  const undo = () => {
    if (job && job.undo && !wantedLook.current && !editing) change(api.undo)
  }
  const redo = () => {
    if (job && job.redo && !wantedLook.current && !editing) change(api.redo)
  }

  const chatShown = wide ? chatBeside : chatOpen
  const talks = !!job && job.status === 'done' && (mode === 'check' || comparing || (helping && !HELPERS[mode].quiet))
  const quiet = first || (checking && !talks) || inBatch || needsOcr // no chat on these pages
  function showChat(open) {
    ;(wide ? setChatBeside : setChatOpen)(open)
    writePref(wide ? 'klade.chat.beside' : 'klade.chat', open ? 'open' : 'closed')
  }

  /** 0 = the usual width */
  function resizeChat(width) {
    const w = width && Math.round(Math.max(320, Math.min(window.innerWidth * 0.6, window.innerWidth - 1000, width)))
    setChatWidth(w)
    writePref('klade.chat.width', String(w))
  }

  function makeSlim(on) {
    setSlim(on)
    writePref('klade.slim', on ? 'on' : 'off')
  }

  /** One of the last presentations, with its report and chat. */
  async function reopen(id) {
    const view = await api.reopen(id)
    setSource(null)
    setOthers([])
    setText('')
    setPasting(false)
    setStyle(null)
    setOlder(null)
    setMode(view.mode)
    if (view.mode in HELPERS) setWish(DEFAULT_WISH)
    if (view.suit) setExample(null)
    setHome(false)
    setOpened(0)
    setStartError('')
    setJob(view)
  }

  const undoRef = useRef({})
  undoRef.current = { undo, redo }
  useEffect(() => {
    const onKey = (e) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || writingIn(e.target)) return
      const key = e.key.toLowerCase()
      if (key !== 'z' && key !== 'y') return
      e.preventDefault()
      if (key === 'y' || e.shiftKey) undoRef.current.redo()
      else undoRef.current.undo()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  async function cancel() {
    const j = jobRef.current
    if (!j) return
    setJob({ ...j, message: 'Cancelling' })
    try {
      const { deleted } = await api.cancelJob(j.id) // one that was only waiting, or just got ready, is gone at once
      if (deleted !== undefined) setJob((cur) => (cur && cur.id === j.id ? { ...cur, ...CANCELLED } : cur))
    } catch (e) {
      setJob((cur) => (cur ? { ...cur, status: 'error', error: e.message } : cur))
    }
  }

  const reset = goHome

  /** Of two files the other one is the older one. */
  const swapFiles = () => change((id) => api.again(id, { swap: true }))

  function onSaved(view) {
    setSettings(view)
    setSettingsOpen(false)
    setBackendError('')
  }

  /* ---- view ---------------------------------------------------------------------------------- */
  return (
    <div className="app" data-chat={chatShown && !quiet ? 'open' : undefined} data-office={checking || undefined} style={chatWidth ? { '--chat-width': `${chatWidth}px` } : undefined}>
      <div className="desk">
        <header className="top">
          <div className="brand">
            <button type="button" className="brand-btn" onClick={goHome} disabled={busy} title="To the first page">
              <Mark />
              <span>Klade</span>
            </button>
          </div>

          <div className="seg" role="radiogroup" aria-label="What do you want to do?">
            {MODES.map((m) => (
              <label key={m.id}>
                <input
                  type="radio"
                  name="mode"
                  value={m.id}
                  checked={!home && mode === m.id}
                  disabled={busy}
                  onChange={() => changeMode(m.id)}
                />
                <span>{m.label}</span>
              </label>
            ))}
          </div>
          <Popover
            label="More"
            className="more-button"
            button={
              <>
                <span>{!home && helping ? HELPERS[mode].name : 'More'}</span>
                <ChevronDown width={16} height={16} />
              </>
            }
          >
            {(close) => (
              <ul className="more-list">
                {Object.entries(HELPERS).map(([id, h]) => (
                  <li key={id}>
                    <button
                      type="button"
                      disabled={busy}
                      aria-current={(!home && mode === id) || undefined}
                      onClick={() => {
                        close()
                        changeMode(id)
                      }}
                    >
                      <svg viewBox="0 0 64 40" aria-hidden="true">
                        {ART[id]}
                      </svg>
                      <span>
                        <b>{h.name}</b>
                        <small>{h.text}</small>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Popover>

          <Search onJob={(id) => choose(id, chosen.length > 1)} onFile={reopen} disabled={busy} />

          <button
            type="button"
            className="engine"
            data-ready={engine.ready || undefined}
            data-dim={mode === 'restyle' || undefined}
            onClick={() => setSettingsOpen(true)}
            aria-label={engine.ready ? `Settings. AI: ${engine.text}` : 'Settings. AI is not set up'}
          >
            <Gear width={17} height={17} />
            <span className="engine-name">{engine.label || 'Settings'}</span>
            {engine.detail && <span className="engine-detail">{engine.detail}</span>}
          </button>
          <LanguageMenu
            value={lang}
            onChange={(id) => {
              setLanguage(id)
              setLang(id)
              tellLook()
            }}
          />
          <ThemeMenu />
          {!quiet && (
            <button type="button" className="engine chat-toggle" aria-pressed={chatShown} onClick={() => showChat(!chatShown)}>
              <Speech width={17} height={17} />
              <span className="engine-name">Chat</span>
            </button>
          )}
        </header>

        <main className="page">
          {!compact && !convert && !first && !batch && !needsOcr && !helping && !(checking && job) && <p className="lede">{LEDE[mode]}</p>}
          {backendError && (
            <p className="notice" data-tone="error" role="alert">
              {backendError}
            </p>
          )}

          {chain && !home && <Steps chain={chain} busy={busy || !!editing} onShow={showStep} onAgain={chainOn} onStop={stopChain} />}
          {batch && job && (
            <button type="button" className="link batch-back" onClick={backToAll}>
              Back to all {batch.items.length} files
            </button>
          )}
          {first ? (
            <Start
              key={home ? 'start' : `start-${mode}`}
              only={home ? '' : mode}
              page={
                home
                  ? null
                  : {
                      asked: asked[mode],
                      onAsked: (value) => askFor(mode, value),
                      older,
                      onOlder: setOlder,
                      ai: { ready: engine.ready, cloud: engine.ready && settings.mode !== 'local' ? engine.label : '', onOpenSettings: () => setSettingsOpen(true) },
                      onExample: examples[mode] && (() => tryExample(mode)),
                    }
              }
              files={chosen}
              onFiles={pickFiles}
              single={single}
              onSingle={setSingle}
              text={text}
              onText={edit(setText)}
              pasting={pasting}
              onPasting={edit(setPasting)}
              onChoose={choose}
              starting={starting}
              error={startError}
              ready={engine.ready}
              onOpenSettings={() => setSettingsOpen(true)}
              onRun={runChain}
            />
          ) : chain && !job && !starting ? null : needsOcr ? (
            <OcrNeed
              onReady={() => {
                if (chain) runStep(chain.steps, chain.at, chain.jobs)
                else if (helping) help(wish)
                else if (batch) {
                  const { door } = batch
                  discardResult()
                  generateAll(door)
                } else generate()
              }}
              onBack={reset}
            />
          ) : inBatch ? (
            <BatchView
              door={batch.door}
              items={batch.items}
              suit={suit}
              onSuit={changeSuit}
              looks={sheetLooks}
              example={example}
              onExample={(file) => changeSuit({}, file)}
              busy={!!editing}
              onOpen={(i) => setJob(batch.items[i].job)}
              onStop={stopAll}
              onReset={reset}
            />
          ) : helping ? (
            <Helpers
              key={mode}
              mode={mode}
              files={chosen}
              onFiles={pickFiles}
              text={text}
              onText={edit(setText)}
              pasting={pasting}
              onPasting={edit(setPasting)}
              opts={wish}
              onOpts={setWish}
              ready={engine.ready}
              onOpenSettings={() => setSettingsOpen(true)}
              onExample={examples[mode] && (() => tryExample(mode))}
              starting={starting}
              error={startError}
              job={job}
              onStart={(said) => help(said)}
              onJob={(next) => setJob((j) => (j && j.id === next.id ? next : j))}
              onReset={() => (job && isLive(job) ? cancel() : goHome())}
              onCancel={cancel}
            />
          ) : comparing ? (
            <CompareView job={job} onReset={reset} onCancel={cancel} onRetry={() => generate()} onSwap={swapFiles} busy={!!editing} onAgain={(compare) => change((id) => api.again(id, { compare }))} />
          ) : checking ? (
            <CheckView job={job} onJob={setJob} onReset={reset} onCancel={cancel} onRetry={() => generate()} ready={engine.ready} cloud={engine.ready && settings.mode !== 'local' ? engine.label : ''} onOpenSettings={() => setSettingsOpen(true)} />
          ) : sewn ? (
            <>
            <SlimSuit
              open={allOpen}
              job={job}
              suit={suit}
              onSuit={changeSuit}
              looks={sheetLooks}
              example={example}
              onExample={(file) => changeSuit({}, file)}
              inert={busy || chatting}
              onExpand={() => setAllOpen(!allOpen)}
              onReset={reset}
            />
            {allOpen && (
              <section className="look-open" aria-label="All settings">
                <LookPanel suit={suit} onSuit={changeSuit} looks={sheetLooks} example={example} exampleLook={exampleLook} onExample={(file) => changeSuit({}, file)} keepsLook={job.suit.same} isBook={isBook} job={job.id} inert={busy || chatting} />
                <Stats job={job} mode={mode} />
                {job.warnings.length > 0 && (
                  <ul className="note">
                    {job.warnings.map((w) => (
                      <li key={w}>{w}</li>
                    ))}
                  </ul>
                )}
              </section>
            )}
            </>
          ) : convert ? (
            <ConvertPage
              file={source}
              onFile={pickSource}
              text={text}
              onText={edit(setText)}
              pasting={pasting}
              onPasting={edit(setPasting)}
              blocker={blocker}
              starting={starting}
              startError={startError}
              job={job}
              onGenerate={() => generate()}
              onCancel={cancel}
              onReset={reset}
              suit={suit}
              onSuit={changeSuit}
              looks={sheetLooks}
              example={example}
              exampleLook={exampleLook}
              onExample={(file) => changeSuit({}, file)}
              keepsLook={keepsLook}
              isBook={isBook}
            />
          ) : compact ? (
            <SlimBoard
              job={job}
              sourceName={job.others && job.others.length ? `${job.source} and ${job.others.length} more` : job.source}
              style={style}
              theme={theme}
              designs={summarize ? designs : []}
              design={opts.design}
              onDesign={(design) => changeLook({ design })}
              follow={opts.follow}
              onFollow={(follow) => changeLook({ follow })}
              onStyle={(file) => changeLook({ follow: '', formats: {} }, file)}
              saved={ownStyles(true)}
              inert={busy || chatting || !!editing}
              onExpand={() => makeSlim(false)}
              onReset={reset}
            />
          ) : (
          <div className="board" data-mode={mode}>
            <SourceSheet
              mode={mode}
              file={source}
              onFile={pickSource}
              others={others}
              onOthers={(more, main) => pickSource(main, more)}
              single={joined}
              text={text}
              onText={edit(setText)}
              pasting={pasting}
              onPasting={edit(setPasting)}
              data={data}
              onData={edit(setData)}
              inert={busy}
            />
            <span className="op" aria-hidden="true">
              +
            </span>
            <StyleSheet
              mode={mode}
              file={style}
              onFile={(file) => changeLook({ follow: '', formats: {} }, file)}
              theme={shownTheme}
              themeLoading={themeLoading}
              designs={opts.output === 'docx' ? [] : designs}
              design={opts.design}
              onDesign={(design) => changeLook({ design })}
              follow={opts.follow}
              onFollow={(follow) => changeLook({ follow })}
              letters={letters}
              saved={opts.output === 'docx' ? null : ownStyles(false)}
              inert={busy || chatting || !!editing}
            />
            <span className="op" aria-hidden="true">
              =
            </span>
            <ResultSheet
              mode={mode}
              style={style}
              theme={shownTheme}
              opts={opts}
              onOpts={edit(setOpts)}
              targetKind={targetKind}
              engineText={engine.text}
              blocker={blocker}
              onOpenSettings={() => setSettingsOpen(true)}
              starting={starting}
              startError={startError}
              job={job}
              onGenerate={() => generate()}
              onCancel={cancel}
              onReset={reset}
            />
          </div>
          )}
          {!job && !batch && (home || (!convert && !starting)) && <Recent key={home ? 'last' : `last-${mode}`} only={home || !checking ? '' : mode} onOpen={reopen} inert={busy} />}
          {lookError && (
            <p className="notice" data-tone="error" role="alert">
              {lookError}
            </p>
          )}
          {sewn && <SheetPreview job={job} busy={chatting || !!editing} onUndo={undo} onRedo={redo} />}
          {deck && (
            <SlideStrip
              job={job}
              opened={opened}
              onOpen={setOpened}
              part={part}
              onPart={setPart}
              locked={chatting}
              editing={!!editing}
              onEdit={editSlide}
              onTake={(i) => change((id) => api.take(id, i))}
              ready={engine.ready}
              onUndo={undo}
              onRedo={redo}
              slim={slim}
              onSlim={makeSlim}
              {...letters}
            />
          )}
        </main>
      </div>

      <Chat
        job={job}
        ready={engine.ready}
        shown={chatShown && !quiet}
        onOpenSettings={() => setSettingsOpen(true)}
        opened={opened}
        partName={PARTS[part].name}
        onOpenSlide={setOpened}
        onNew={writeNew}
        onSend={ask}
        onStop={() => api.stopChat(job.id).catch(() => {})}
        onUndo={undo}
        error={chatError}
        onHide={() => showChat(false)}
        onWidth={resizeChat}
        converting={convert}
        office={checking ? mode : ''}
        cloud={engine.ready && settings.mode !== 'local' ? engine.label : ''}
      />
      <SettingsDialog open={settingsOpen} settings={settings} onClose={() => setSettingsOpen(false)} onSaved={onSaved} />
    </div>
  )
}
