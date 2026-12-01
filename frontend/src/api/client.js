/**
 * API / WebSocket base URL helpers.
 *
 * Dev (Vite): leave VITE_API_BASE unset → `/api` and `/ws` via proxy.
 * Production (Vercel): set VITE_API_BASE to the public API origin, e.g.
 *   VITE_API_BASE=https://api.example.com
 * WebSockets use the same host (http→ws, https→wss) unless VITE_WS_BASE is set.
 */

import { getAccessToken } from '../lib/supabase.js'

const API_BASE = (import.meta.env.VITE_API_BASE || '/api').replace(/\/$/, '')

function wsOriginFromApiBase(apiBase) {
  if (import.meta.env.VITE_WS_BASE) {
    return String(import.meta.env.VITE_WS_BASE).replace(/\/$/, '')
  }
  // Absolute API URL → derive ws/wss origin
  if (/^https?:\/\//i.test(apiBase)) {
    const u = new URL(apiBase)
    u.protocol = u.protocol === 'https:' ? 'wss:' : 'ws:'
    return u.origin
  }
  // Relative (Vite proxy): same page host under /ws
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${window.location.host}/ws`
}

async function authHeaders() {
  try {
    const token = await getAccessToken()
    if (token) return { Authorization: `Bearer ${token}` }
  } catch {
    /* supabase optional */
  }
  return {}
}

async function request(path, options = {}) {
  let res
  try {
    const bearer = await authHeaders()
    // Pull headers out first — spreading `...options` after would wipe Authorization.
    const { headers: optHeaders, ...rest } = options
    res = await fetch(`${API_BASE}${path}`, {
      credentials: 'include',
      ...rest,
      headers: {
        Accept: 'application/json',
        ...bearer,
        ...(optHeaders || {}),
      },
    })
  } catch {
    throw new Error('API unreachable — is the backend running on :8000?')
  }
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
  if (res.status === 204) return null
  return res.json()
}

export function getHealth() {
  return request('/health')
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
  const base = wsOriginFromApiBase(API_BASE)
  return `${base}/runs/${encodeURIComponent(runId)}/play`
}

export function getLiveStatus() {
  return request('/live')
}

export function getLiveSnapshot(tapeLimit = 40, headlineLimit = 40) {
  const q = new URLSearchParams({
    tape_limit: String(tapeLimit),
    headline_limit: String(headlineLimit),
  })
  return request(`/live/snapshot?${q}`)
}

export function getLiveSeries(symbol) {
  const q = new URLSearchParams({ symbol })
  return request(`/live/series?${q}`)
}

export function getLiveStrategies() {
  return request('/live/strategies')
}

export function getLiveComposite() {
  return request('/live/composite')
}

export function getLivePortfolio() {
  return request('/live/portfolio')
}

export function getAuthMode() {
  return request('/auth/mode')
}

export function login(username, password) {
  return request('/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
}

export function logout() {
  return request('/auth/logout', { method: 'POST' })
}

export function getMe() {
  return request('/me')
}

export function patchMe(body) {
  return request('/me', {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export function getMyPortfolio() {
  return request('/me/portfolio')
}

export function getMyFills() {
  return request('/me/fills')
}

export function getMyOrders() {
  return request('/me/orders')
}

export function placeOrder(body) {
  return request('/orders', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export function cancelOrder(orderId, { symbol } = {}) {
  const q = symbol ? `?symbol=${encodeURIComponent(symbol)}` : ''
  return request(`/orders/${encodeURIComponent(orderId)}${q}`, { method: 'DELETE' })
}

export function getLiveEconomy() {
  return request('/live/economy')
}

export function getLiveListings() {
  return request('/live/listings')
}

export function getLiveListing(symbol) {
  return request(`/live/listings/${encodeURIComponent(symbol)}`)
}

export function liveSocketUrl() {
  const base = wsOriginFromApiBase(API_BASE)
  return `${base}/live/stream`
}

export function getSession() {
  return request('/session')
}

export function listDays() {
  return request('/days')
}

export function getDay(tradingDate) {
  return request(`/days/${encodeURIComponent(tradingDate)}`)
}

export function getDaySnapshot(tradingDate, tick, { tapeLimit = 40, headlineLimit = 16 } = {}) {
  const q = new URLSearchParams({
    t: String(tick),
    tape_limit: String(tapeLimit),
    headline_limit: String(headlineLimit),
  })
  return request(`/days/${encodeURIComponent(tradingDate)}/snapshot?${q}`)
}

export function getDaySeries(tradingDate, symbol, tick) {
  const q = new URLSearchParams({ symbol })
  if (tick != null) q.set('t', String(tick))
  return request(`/days/${encodeURIComponent(tradingDate)}/series?${q}`)
}

export function getDaySummary(tradingDate) {
  return request(`/days/${encodeURIComponent(tradingDate)}/summary`)
}

export function getDayStrategies(tradingDate, tick) {
  // reuse snapshot strategies via summary when available; fall back empty
  return getDaySummary(tradingDate).catch(() => ({ strategies: [] }))
}
