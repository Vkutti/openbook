import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  getHealth,
  getLiveSeries,
  getLiveSnapshot,
  getLiveStatus,
  getLiveStrategies,
  getSession,
} from '../api/client'

const TICKS = {
  '1H': 60,
  '24H': 390,
  '7D': 390 * 7,
  '30D': 390 * 30,
  ALL: null,
}

function bookPrice(book) {
  if (!book) return null
  return book.mid ?? book.last ?? null
}

export function useOverview(pollMs = 2000) {
  const [health, setHealth] = useState(null)
  const [session, setSession] = useState(null)
  const [live, setLive] = useState(null)
  const [snapshot, setSnapshot] = useState(null)
  const [strategies, setStrategies] = useState([])
  const [seriesBySymbol, setSeriesBySymbol] = useState({})
  const [timeframe, setTimeframe] = useState('24H')
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [updatedAt, setUpdatedAt] = useState(null)

  const refresh = useCallback(async ({ soft = false } = {}) => {
    if (!soft) setLoading(true)
    try {
      const [h, sess, st, snap, strat] = await Promise.all([
        getHealth(),
        getSession(),
        getLiveStatus(),
        getLiveSnapshot(),
        getLiveStrategies().catch(() => ({ strategies: [] })),
      ])
      setHealth(h)
      setSession(sess)
      setLive(st)
      setSnapshot(snap)
      setStrategies(strat.strategies || snap.strategies || [])
      setError(null)
      setUpdatedAt(new Date())

      const symbols = snap.symbols || st.day?.symbols || []
      const seriesEntries = await Promise.all(
        symbols.map(async (sym) => {
          try {
            const ser = await getLiveSeries(sym)
            return [sym, ser]
          } catch {
            return [sym, null]
          }
        }),
      )
      setSeriesBySymbol(Object.fromEntries(seriesEntries))
    } catch (err) {
      setError(err.message || 'Failed to load market overview')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    refresh()
    const id = setInterval(() => refresh({ soft: true }), pollMs)
    return () => clearInterval(id)
  }, [refresh, pollMs])

  const symbols = snapshot?.symbols || []
  const books = snapshot?.books || {}

  const metrics = useMemo(() => {
    const volumes = symbols.map((s) => Number(books[s]?.volume || 0))
    const totalVolume = volumes.reduce((a, b) => a + b, 0)
    const trades = strategies.reduce((a, s) => a + Number(s.trades || 0), 0)
    const agents = strategies.length
    const types = live?.day?.trader_types || session?.latest_day?.trader_types || {}
    const participants =
      live?.day?.trader_count ||
      session?.latest_day?.trader_count ||
      (types && typeof Object.values(types)[0] === 'number'
        ? Object.values(types).reduce((a, b) => a + b, 0)
        : Object.keys(types).length)
    const activeInstruments = symbols.filter((s) => bookPrice(books[s]) != null).length
    return {
      totalVolume,
      trades,
      agents,
      participants: participants || agents,
      activeInstruments,
      instruments: symbols.length,
    }
  }, [symbols, books, strategies, live, session])

  const movers = useMemo(() => {
    const rows = symbols.map((sym) => {
      const book = books[sym] || {}
      const pts = (seriesBySymbol[sym]?.points || []).filter(
        (p) => (p.mid ?? p.last) != null,
      )
      const last = bookPrice(book)
      const first = pts.length ? pts[0].mid ?? pts[0].last : null
      const change = first != null && last != null && first !== 0 ? last / first - 1 : null
      const abs = first != null && last != null ? last - first : null
      return {
        symbol: sym,
        price: last,
        change,
        abs,
        volume: book.volume || 0,
        trades: null,
        sector: book.sector,
      }
    })
    const withChange = rows.filter((r) => r.change != null)
    const mostActive = [...rows].sort((a, b) => b.volume - a.volume)
    const gainers = [...withChange].sort((a, b) => b.change - a.change)
    const decliners = [...withChange].sort((a, b) => a.change - b.change)
    return { mostActive, gainers, decliners }
  }, [symbols, books, seriesBySymbol])

  const compositeSeries = useMemo(() => {
    // Equal-weight mid composite across listed symbols (real series only).
    // Prefer wall_ts so live pulse points don't collapse onto the same sim tick.
    const bucketKey = (p) => {
      if (p.wall_ts != null && Number(p.wall_ts) > 1e9) {
        return Math.floor(Number(p.wall_ts))
      }
      if (p.live_seq != null) return Number(p.tick) * 1_000_000 + Number(p.live_seq)
      return Number(p.tick)
    }
    const tickMap = new Map()
    for (const sym of symbols) {
      for (const p of seriesBySymbol[sym]?.points || []) {
        const px = p.mid ?? p.last
        if (px == null) continue
        const key = bucketKey(p)
        const bucket = tickMap.get(key) || { tick: key, sum: 0, n: 0 }
        bucket.sum += Number(px)
        bucket.n += 1
        tickMap.set(key, bucket)
      }
    }
    let points = [...tickMap.values()]
      .sort((a, b) => a.tick - b.tick)
      .map((b) => ({ tick: b.tick, value: b.sum / b.n }))

    const window = TICKS[timeframe]
    if (window != null && points.length > window) {
      points = points.slice(-window)
    }
    return points
  }, [symbols, seriesBySymbol, timeframe])

  const executions = useMemo(() => {
    const tape = [...(snapshot?.tape || [])].reverse()
    return tape.map((t, i) => ({
      id: `${t.tick}-${t.symbol}-${i}`,
      symbol: t.symbol,
      price: t.price,
      quantity: t.quantity,
      buyType: t.buy_type,
      sellType: t.sell_type,
      tick: t.tick,
      side: t.buy_type && t.sell_type ? 'cross' : null,
    }))
  }, [snapshot])

  const activity = useMemo(() => {
    const events = []
    for (const h of snapshot?.headlines || []) {
      events.push({
        id: `h-${h.tick}-${h.headline}`,
        type: 'headline',
        label: h.headline,
        meta: [h.kind, h.symbol || h.sector].filter(Boolean).join(' · '),
        tick: h.tick,
      })
    }
    for (const t of (snapshot?.tape || []).slice(-12)) {
      events.push({
        id: `t-${t.tick}-${t.symbol}-${t.price}`,
        type: 'trade',
        label: `${t.symbol} ${t.quantity}@${Number(t.price).toFixed(2)}`,
        meta: [t.buy_type, t.sell_type].filter(Boolean).join(' → '),
        tick: t.tick,
      })
    }
    return events.sort((a, b) => (b.tick || 0) - (a.tick || 0)).slice(0, 24)
  }, [snapshot])

  return {
    loading,
    error,
    health,
    session,
    live,
    snapshot,
    strategies,
    metrics,
    movers,
    compositeSeries,
    executions,
    activity,
    timeframe,
    setTimeframe,
    timeframes: Object.keys(TICKS),
    updatedAt,
    refresh,
    connected: Boolean(health?.ok),
  }
}
