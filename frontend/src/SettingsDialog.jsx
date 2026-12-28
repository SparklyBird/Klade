import { useEffect, useId, useRef, useState } from 'react'
import { api } from './api.js'
import { Alert, Check, Close, Eye } from './Icons.jsx'

const PROVIDERS = [
  ['', 'Detect from the key'],
  ['anthropic', 'Claude (Anthropic)'],
  ['openai', 'OpenAI'],
  ['gemini', 'Google Gemini'],
  ['openrouter', 'OpenRouter'],
  ['xai', 'xAI Grok'],
  ['groq', 'Groq'],
  ['custom', 'Own server: LM Studio, Ollama, llama.cpp'],
]

const initial = (s) => ({
  mode: s?.mode === 'local' ? 'local' : 'api',
  apiKey: '',
  clearKey: false,
  provider: s?.provider || '',
  model: s?.model || '',
  baseUrl: s?.baseUrl || '',
  modelPath: s?.modelPath || '',
  writerPath: s?.writerPath || '',
  nCtx: s?.nCtx ?? 8192,
  nGpuLayers: s?.nGpuLayers ?? -1,
})

const clamp = (v, lo, hi, fallback) => {
  const n = parseInt(v, 10)
  return Number.isFinite(n) ? Math.min(hi, Math.max(lo, n)) : fallback
}

function lookAt(path, nCtx, open, show) {
  const p = path.trim()
  if (!open || !p) {
    show(null)
    return undefined
  }
  let live = true
  const t = setTimeout(() => {
    api
      .checkModel(p, clamp(nCtx, 2048, 262144, 8192))
      .then((r) => live && show(r))
      .catch((e) => live && show({ exists: false, message: e.message }))
  }, 400)
  return () => {
    live = false
    clearTimeout(t)
  }
}

function Found({ check }) {
  if (!check) return null
  return (
    <p className="notice" data-tone={check.ready ? 'ok' : check.exists ? 'warn' : 'error'} role="status">
      {check.ready ? <Check width={16} height={16} /> : <Alert width={16} height={16} />}
      <span>{check.message}</span>
    </p>
  )
}

export default function SettingsDialog({ open, settings, onClose, onSaved }) {
  const id = useId()
  const ref = useRef(null)
  const [f, setF] = useState(() => initial(settings))
  const [showKey, setShowKey] = useState(false)
  const [detected, setDetected] = useState(null)
  const [models, setModels] = useState([])
  const [keyCheck, setKeyCheck] = useState(null) // {ok, text}
  const [checking, setChecking] = useState(false)
  const [pathCheck, setPathCheck] = useState(null)
  const [writerCheck, setWriterCheck] = useState(null)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const set = (patch) => setF((cur) => ({ ...cur, ...patch }))

  /* open / close the native dialog */
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) {
      setF(initial(settings))
      setShowKey(false)
      setDetected(null)
      setModels([])
      setKeyCheck(null)
      setPathCheck(null)
      setWriterCheck(null)
      setError('')
      d.showModal()
    } else if (!open && d.open) {
      d.close()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  /* provider detection while typing a key */
  useEffect(() => {
    const key = f.apiKey.trim()
    if (!open || !key) {
      setDetected(null)
      return undefined
    }
    let live = true
    const t = setTimeout(() => {
      api
        .detectKey(key)
        .then((r) => live && setDetected(r))
        .catch(() => live && setDetected(null))
    }, 250)
    return () => {
      live = false
      clearTimeout(t)
    }
  }, [f.apiKey, open])

  /* model file check while typing a path */
  useEffect(() => lookAt(f.modelPath, f.nCtx, open, setPathCheck), [f.modelPath, f.nCtx, open])
  useEffect(() => lookAt(f.writerPath, f.nCtx, open, setWriterCheck), [f.writerPath, f.nCtx, open])

  async function checkKey() {
    setChecking(true)
    setKeyCheck(null)
    try {
      const r = await api.listModels({
        apiKey: f.apiKey.trim(),
        provider: f.provider || null,
        baseUrl: f.baseUrl.trim() || null,
      })
      setModels(r.models || [])
      if (r.provider === 'custom') {
        // the field stays empty, so Klade takes whatever runs there next time too
        const name = f.model.trim() || r.defaultModel
        setKeyCheck(name ? { ok: true, text: `The server answers. Klade uses ${name}.` } : { ok: false, text: 'The server has no model yet. Load one there and try again.' })
        return
      }
      if (!f.model && r.defaultModel) set({ model: r.defaultModel })
      setKeyCheck({ ok: true, text: r.models.length === 1 ? 'Key works. 1 model available.' : `Key works. ${r.models.length} models available.` })
    } catch (e) {
      setKeyCheck({ ok: false, text: e.message })
    } finally {
      setChecking(false)
    }
  }

  async function save(e) {
    e.preventDefault()
    setSaving(true)
    setError('')
    try {
      const view = await api.saveSettings({
        mode: f.mode,
        apiKey: f.apiKey.trim() || undefined,
        clearKey: f.clearKey,
        provider: f.provider || null,
        model: f.model.trim() || null,
        modelPath: f.modelPath.trim().replace(/^"+|"+$/g, ''),
        writerPath: f.writerPath.trim().replace(/^"+|"+$/g, ''),
        baseUrl: f.baseUrl.trim() || null,
        nCtx: clamp(f.nCtx, 2048, 262144, 8192),
        nGpuLayers: clamp(f.nGpuLayers, -1, 1000, -1),
      })
      onSaved(view)
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  /* what the key chip says */
  let chip = null
  if (f.apiKey.trim()) {
    chip = detected?.label
      ? { tone: 'ok', text: detected.label }
      : detected
        ? { tone: 'warn', text: 'Key format not recognised. Pick a provider under Advanced.' }
        : null
  } else if (settings?.hasKey && !f.clearKey) {
    chip = { tone: 'ok', text: `Saved key ${settings.apiKeyMasked}${settings.providerLabel ? `, ${settings.providerLabel}` : ''}` }
  } else if (f.clearKey) {
    chip = { tone: 'warn', text: 'The saved key is removed when you save.' }
  }

  const apiOff = f.mode !== 'api'
  const localOff = f.mode !== 'local'
  const own = f.provider === 'custom' || (!f.provider && !!f.baseUrl.trim())
  const canCheck = !apiOff && !checking && (f.apiKey.trim() || settings?.hasKey || f.baseUrl.trim())

  return (
    <dialog
      ref={ref}
      className="dialog"
      aria-labelledby={`${id}-title`}
      onClose={onClose}
      onClick={(e) => {
        if (e.target === ref.current) onClose()
      }}
    >
      <form className="dialog-body" onSubmit={save}>
        <div className="dialog-head">
          <h2 id={`${id}-title`}>Settings</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close settings">
            <Close />
          </button>
        </div>

        <div className="seg seg-wide" role="radiogroup" aria-label="AI engine">
          <label>
            <input type="radio" name={`${id}-mode`} checked={f.mode === 'api'} onChange={() => set({ mode: 'api' })} />
            <span>Cloud API</span>
          </label>
          <label>
            <input type="radio" name={`${id}-mode`} checked={f.mode === 'local'} onChange={() => set({ mode: 'local' })} />
            <span>Local model</span>
          </label>
        </div>

        <fieldset className="panel" disabled={apiOff}>
          <legend>Cloud API</legend>
          <label className="field" htmlFor={`${id}-key`}>
            <span className="label">AI API key</span>
          </label>
          <div className="input-row">
            <input
              id={`${id}-key`}
              type={showKey ? 'text' : 'password'}
              autoComplete="off"
              spellCheck={false}
              placeholder={settings?.hasKey && !f.clearKey ? 'Paste a new key to replace it' : 'Paste your API key'}
              value={f.apiKey}
              onChange={(e) => set({ apiKey: e.target.value, clearKey: false })}
            />
            <button
              type="button"
              className="icon-btn"
              onClick={() => setShowKey((v) => !v)}
              aria-label={showKey ? 'Hide key' : 'Show key'}
              aria-pressed={showKey}
            >
              <Eye off={showKey} />
            </button>
          </div>
          {!chip && (
            <p className="note">
              {own ? 'Your own server usually needs no key, only its address under Advanced.' : 'Works with OpenAI, Claude, Gemini, OpenRouter, xAI and Groq.'}
            </p>
          )}
          {chip && (
            <p className="notice" data-tone={chip.tone}>
              {chip.tone === 'ok' ? <Check width={16} height={16} /> : <Alert width={16} height={16} />}
              <span>{chip.text}</span>
            </p>
          )}
          <div className="row">
            <button type="button" className="btn ghost" disabled={!canCheck} onClick={checkKey}>
              {checking ? 'Checking' : own ? 'Check server' : 'Check key'}
            </button>
            {settings?.hasKey && !f.clearKey && !f.apiKey.trim() && (
              <button type="button" className="link" onClick={() => set({ clearKey: true })}>
                Remove saved key
              </button>
            )}
          </div>
          {keyCheck && (
            <p className="notice" data-tone={keyCheck.ok ? 'ok' : 'error'} role="status">
              {keyCheck.ok ? <Check width={16} height={16} /> : <Alert width={16} height={16} />}
              <span>{keyCheck.text}</span>
            </p>
          )}

          <details className="adv">
            <summary>Advanced</summary>
            <div className="adv-body">
              <label className="field">
                <span className="label">Provider</span>
                <select value={f.provider} onChange={(e) => set({ provider: e.target.value })}>
                  {PROVIDERS.map(([v, l]) => (
                    <option key={v} value={v}>
                      {l}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="label">Model</span>
                <input
                  type="text"
                  list={`${id}-models`}
                  placeholder="Chosen automatically"
                  spellCheck={false}
                  value={f.model}
                  onChange={(e) => set({ model: e.target.value })}
                />
                <datalist id={`${id}-models`}>
                  {models.map((m) => (
                    <option key={m} value={m} />
                  ))}
                </datalist>
              </label>
              <label className="field">
                <span className="label">Base URL</span>
                <input
                  type="text"
                  inputMode="url"
                  placeholder={own ? 'http://127.0.0.1:8000/v1' : 'Only for Ollama, LM Studio or other servers'}
                  spellCheck={false}
                  value={f.baseUrl}
                  onChange={(e) => set({ baseUrl: e.target.value })}
                />
              </label>
            </div>
          </details>
        </fieldset>

        <fieldset className="panel" disabled={localOff}>
          <legend>Local model</legend>
          <label className="field" htmlFor={`${id}-path`}>
            <span className="label">Path to model</span>
          </label>
          <input
            id={`${id}-path`}
            type="text"
            autoComplete="off"
            spellCheck={false}
            placeholder={'C:\\Models\\model.gguf'}
            value={f.modelPath}
            onChange={(e) => set({ modelPath: e.target.value })}
          />
          <p className="note">Paste the path from Windows “Copy as path”. Quotes are fine.</p>
          <Found check={pathCheck} />
          <label className="field" htmlFor={`${id}-writer`}>
            <span className="label">Model for Latvian texts (optional)</span>
          </label>
          <input
            id={`${id}-writer`}
            type="text"
            autoComplete="off"
            spellCheck={false}
            placeholder={'C:\\Models\\EuroLLM-9B.gguf'}
            value={f.writerPath}
            onChange={(e) => set({ writerPath: e.target.value })}
          />
          <p className="note">Many models invent Latvian words. One made for European languages, like EuroLLM, writes better but understands less. It is used only to translate into Latvian, to correct Latvian and to write new Latvian files.</p>
          <Found check={writerCheck} />

          <details className="adv">
            <summary>Advanced</summary>
            <div className="adv-body">
              <label className="field">
                <span className="label">Context size (tokens)</span>
                <input
                  type="number"
                  min="2048"
                  max="262144"
                  step="1024"
                  value={f.nCtx}
                  onChange={(e) => set({ nCtx: e.target.value })}
                />
                <small>How much text the model reads per step. Larger needs more graphics memory.</small>
              </label>
              <label className="field">
                <span className="label">Layers on the GPU</span>
                <input
                  type="number"
                  min="-1"
                  max="1000"
                  value={f.nGpuLayers}
                  onChange={(e) => set({ nGpuLayers: e.target.value })}
                />
                <small>-1 is automatic: as many as fit. 0 uses only the CPU.</small>
              </label>
            </div>
          </details>
        </fieldset>

        {error && (
          <p className="notice" data-tone="error" role="alert">
            <Alert width={16} height={16} />
            <span>{error}</span>
          </p>
        )}

        <div className="dialog-foot">
          <button type="button" className="btn ghost" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn primary" disabled={saving}>
            {saving ? 'Saving' : 'Save settings'}
          </button>
        </div>
      </form>
    </dialog>
  )
}
