export function fmtPrice(value, digits = 2) {
  if (value == null || Number.isNaN(value)) return '—'
  return Number(value).toFixed(digits)
}

export function fmtInt(value) {
  if (value == null || Number.isNaN(value)) return '—'
  return Number(value).toLocaleString('en-US')
}

export function fmtNotional(value) {
  if (value == null || Number.isNaN(value)) return '—'
  if (Math.abs(value) >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`
  if (Math.abs(value) >= 1_000) return `${(value / 1_000).toFixed(1)}K`
  return value.toFixed(0)
}

export function fmtBps(spread, mid) {
  if (spread == null || mid == null || mid <= 0) return '—'
  return `${((spread / mid) * 10000).toFixed(1)}`
}

export function fmtPct(change) {
  if (change == null || Number.isNaN(change)) return '—'
  const sign = change > 0 ? '+' : ''
  return `${sign}${(change * 100).toFixed(2)}%`
}

export function tickToLabel(tick, fallback = '') {
  if (tick == null) return fallback
  const day = Math.floor(tick / 390) + 1
  const minute = tick % 390
  const hour = 9 + Math.floor((30 + minute) / 60)
  const min = (30 + minute) % 60
  const hh = String(hour).padStart(2, '0')
  const mm = String(min).padStart(2, '0')
  return `D${day} ${hh}:${mm}`
}

export function shortStrategy(name) {
  if (!name) return '—'
  return name.replace(/Trader$/, '').replace(/MarketMaker/, 'MM')
}
