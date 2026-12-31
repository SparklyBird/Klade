// Thin client for Klade's local server. Same-origin only.
const BASE = '/api'

function messageFrom(body, fallback) {
  if (!body) return fallback
  const d = body.detail ?? body.message ?? body.error
  if (typeof d === 'string' && d) return d
  if (Array.isArray(d)) {
    // FastAPI validation errors: [{loc:[...], msg:'...'}]
    const parts = d.map((e) => (e && e.msg ? e.msg : '')).filter(Boolean)
    if (parts.length) return parts.join('. ')
  }
  return fallback
}

async function request(path, { method = 'GET', json, form } = {}) {
  const headers = {}
  let body
  if (method !== 'GET') headers['X-Klade'] = '1' // required by the local-only guard
  if (json !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(json)
  } else if (form) {
    body = form
  }
  let res
  try {
    res = await fetch(BASE + path, { method, headers, body })
  } catch {
    throw new Error('Klade is not running. Start it again.')
  }
  let data = null
  const type = res.headers.get('content-type') || ''
  if (type.includes('application/json')) {
    try {
      data = await res.json()
    } catch {
      data = null
    }
  }
  if (!res.ok) throw Object.assign(new Error(messageFrom(data, `Request failed (${res.status}).`)), { status: res.status })
  return data
}

export const api = {
  getSettings: () => request('/settings'),
  saveSettings: (s) => request('/settings', { method: 'PUT', json: s }),
  detectKey: (apiKey) => request('/settings/detect-key', { method: 'POST', json: { apiKey } }),
  listModels: (body) => request('/settings/models', { method: 'POST', json: body }),
  checkModel: (modelPath, nCtx) => request('/settings/check-model', { method: 'POST', json: { modelPath, nCtx } }),
  createJob: (form) => request('/jobs', { method: 'POST', form }),
  getJob: (id) => request(`/jobs/${id}`),
  cancelJob: (id) => request(`/jobs/${id}`, { method: 'DELETE' }),
  designs: (color = '') => request(`/designs${color ? `?color=${color.replace('#', '')}` : ''}`),
  fonts: () => request('/fonts'),
  sheetLooks: (color = '') => request(`/sheet-looks${color ? `?color=${color.replace('#', '')}` : ''}`),
  readSheetLook: (form) => request('/sheet-look', { method: 'POST', form }),
  suit: (id, form) => request(`/jobs/${id}/suit`, { method: 'POST', form }),
  sheets: (id) => request(`/jobs/${id}/sheets`),
  openResult: (id, folder = false) => request(`/jobs/${id}/open`, { method: 'POST', json: { folder } }),
  edit: (id, action) => request(`/jobs/${id}/edit`, { method: 'POST', json: action }),
  visuals: (id) => request(`/jobs/${id}/visuals`),
  visualUrl: (id, name) => `${BASE}/jobs/${id}/visuals/${name}/picture`,
  offer: (id, slide, kind) => request(`/jobs/${id}/versions`, { method: 'POST', json: { slide, kind } }),
  offered: (id) => request(`/jobs/${id}/versions`),
  offerUrl: (id, i, print) => `${BASE}/jobs/${id}/versions/${i}/picture?v=${print}`,
  take: (id, i) => request(`/jobs/${id}/versions/${i}`, { method: 'POST' }),
  present: (id) => request(`/jobs/${id}/present`, { method: 'POST' }),
  fullUrl: (id, n, version) => `${BASE}/jobs/${id}/slides/${n}?full=true&v=${version}`,
  redo: (id) => request(`/jobs/${id}/redo`, { method: 'POST' }),
  filesFromClipboard: () => request('/files/clipboard', { method: 'POST' }),
  filesFromText: (text) => request('/files/paths', { method: 'POST', json: { text: text.slice(0, 20000) } }),
  pickFiles: () => request('/files/pick', { method: 'POST' }),
  sendFile: (file) => {
    const form = new FormData()
    form.append('file', file)
    return request('/files', { method: 'POST', form })
  },
  again: (id, asked) => request(`/jobs/${id}/again`, { method: 'POST', json: asked }),
  examples: () => request('/examples'),
  look: (colors) => request('/look', { method: 'POST', json: colors }),
  exampleFile: async (name) => {
    const res = await fetch(`${BASE}/examples/${encodeURIComponent(name)}`)
    if (!res.ok) throw new Error('The example is not there any more.')
    return new File([await res.blob()], name)
  },
  recognise: (file) => {
    const form = new FormData()
    form.append('file', file)
    return request('/recognise', { method: 'POST', form })
  },
  pictureUrl: (id) => `${BASE}/files/${id}/picture`,
  ocr: () => request('/ocr'),
  getOcr: () => request('/ocr', { method: 'POST' }),
  saveAll: (ids) => request('/save-all', { method: 'POST', json: { ids } }),
  styles: () => request('/styles'),
  keepStyle: (form) => request('/styles', { method: 'POST', form }),
  forgetStyle: (id) => request(`/styles/${id}`, { method: 'DELETE' }),
  styleExample: async (s) => {
    const res = await fetch(`${BASE}/styles/${s.id}/example`)
    if (!res.ok) throw new Error('The example file of this style is gone.')
    return Object.assign(new File([await res.blob()], s.example || 'Example'), { key: `${s.example}|saved|${s.id}` })
  },
  recent: () => request('/recent'),
  reopen: (id) => request(`/recent/${id}`, { method: 'POST' }),
  forgetAll: () => request('/recent', { method: 'DELETE' }),
  forget: (id) => request(`/recent/${id}`, { method: 'DELETE' }),
  coverUrl: (id, time) => `${BASE}/recent/${id}/cover?v=${time}`,
  styleFile: async (id, key) => {
    const res = await fetch(`${BASE}/jobs/${id}/style`)
    if (!res.ok) throw new Error('The example deck is gone.')
    const [name, , changed] = key.split('|')
    return Object.assign(new File([await res.blob()], name || 'Example.pptx', { lastModified: Number(changed) || 0 }), { key })
  },
  plan: (text, files) => request('/plan', { method: 'POST', json: { text, files } }),
  stopPlan: () => request('/plan', { method: 'DELETE' }),
  words: () => request('/words'),
  forgetWord: (before, after) => request('/words/forget', { method: 'POST', json: { before, after } }),
  signatureUrl: (time) => `${BASE}/signature?v=${time}`,
  keepSignature: (file) => {
    const form = new FormData()
    form.append('file', file)
    return request('/signature', { method: 'POST', form })
  },
  forgetSignature: () => request('/signature', { method: 'DELETE' }),
  pickFolder: () => request('/folder/pick', { method: 'POST' }),
  openFound: (id, n, folder) => request(`/jobs/${id}/found`, { method: 'POST', json: { n, folder } }),
  forgetFound: () => request('/found', { method: 'DELETE' }),
  help: (id, body) => request(`/jobs/${id}/helper`, { method: 'POST', json: body }),
  fix: (id, changes) => request(`/jobs/${id}/fix`, { method: 'POST', json: { changes } }),
  okay: (id, key, off = false) => request(`/jobs/${id}/okay`, { method: 'POST', json: { key, off } }),
  unfix: (id) => request(`/jobs/${id}/unfix`, { method: 'POST' }),
  undo: (id) => request(`/jobs/${id}/undo`, { method: 'POST' }),
  chat: (id, body) => request(`/jobs/${id}/chat`, { method: 'POST', json: body }),
  closer: (id, window) => request(`/jobs/${id}/closer`, { method: 'POST', json: { window } }),
  stopChat: (id) => request(`/jobs/${id}/chat`, { method: 'DELETE' }),
  readLook: (form) => request('/style', { method: 'POST', form }),
  changeLook: (id, form) => request(`/jobs/${id}/look`, { method: 'POST', form }),
  slideUrl: (id, n, version) => `${BASE}/jobs/${id}/slides/${n}?v=${version}`,
  downloadUrl: (id, format) => `${BASE}/jobs/${id}/download${format ? `?format=${format}` : ''}`,
}
