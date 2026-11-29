const API_BASE = import.meta.env.VITE_API_BASE || '/api'

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { Accept: 'application/json', ...(options.headers || {}) },
    ...options,
  })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      detail = body.detail || detail
    } catch {
      /* ignore */
    }
    throw new Error(detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export function listRuns() {
  return request('/runs')
}

export function getRun(runId) {
  return request(`/runs/${encodeURIComponent(runId)}`)
}

export function getSnapshot(runId, tick, { tapeLimit = 40, headlineLimit = 16 } = {}) {
  const q = new URLSearchParams({
    t: String(tick),
    tape_limit: String(tapeLimit),
    headline_limit: String(headlineLimit),
  })
  return request(`/runs/${encodeURIComponent(runId)}/snapshot?${q}`)
}

export function getSeries(runId, symbol, tick) {
  const q = new URLSearchParams({ symbol })
  if (tick != null) q.set('t', String(tick))
  return request(`/runs/${encodeURIComponent(runId)}/series?${q}`)
}

export function getStrategies(runId, tick) {
  const q = new URLSearchParams()
  if (tick != null) q.set('t', String(tick))
  const suffix = q.toString() ? `?${q}` : ''
  return request(`/runs/${encodeURIComponent(runId)}/strategies${suffix}`)
}

export function playSocketUrl(runId) {
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  const host = window.location.host
  // Vite proxies /ws → backend
  return `${proto}://${host}/ws/runs/${encodeURIComponent(runId)}/play`
}

export function getLiveStatus() {
  return request('/live')
}

export function getLiveSnapshot(tapeLimit = 40) {
  const q = new URLSearchParams({ tape_limit: String(tapeLimit) })
  return request(`/live/snapshot?${q}`)
}

export function getLiveSeries(symbol) {
  const q = new URLSearchParams({ symbol })
  return request(`/live/series?${q}`)
}

export function getLiveStrategies() {
  return request('/live/strategies')
}

export function liveSocketUrl() {
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  const host = window.location.host
  return `${proto}://${host}/ws/live/stream`
}
