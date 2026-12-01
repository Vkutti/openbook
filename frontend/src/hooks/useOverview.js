import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  getHealth,
  getLiveComposite,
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
  const [compositePoints, setCompositePoints] = useState([])
  const [moverRows, setMoverRows] = useState([])
  const [timeframe, setTimeframe] = useState('24H')
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [updatedAt, setUpdatedAt] = useState(null)

  const refresh = useCallback(async ({ soft = false } = {}) => {
    if (!soft) setLoading(true)
    try {
      // Fast path: health alone flips "connected"
      const h = await getHealth()
      setHealth(h)

      const [sess, st, snap, composite] = await Promise.all([
        getSession().catch(() => null),
        getLiveStatus().catch(() => null),
        getLiveSnapshot().catch(() => null),
        getLiveComposite().catch(() => null),
      ])
      setSession(sess)
      setLive(st)
      if (snap) {
        setSnapshot(snap)
        setStrategies(snap.strategies || [])
      } else {
        const strat = await getLiveStrategies().catch(() => ({ strategies: [] }))
        setStrategies(strat.strategies || [])
      }
      if (composite) {
        setCompositePoints(composite.points || [])
        if (composite.movers?.length) setMoverRows(composite.movers)
        else if (snap?.movers?.length) setMoverRows(snap.movers)
      } else if (snap?.movers?.length) {
        setMoverRows(snap.movers)
        setCompositePoints(snap.composite || [])
      }
      setError(null)
      setUpdatedAt(new Date())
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
    const rows = (moverRows.length ? moverRows : symbols.map((sym) => {
      const book = books[sym] || {}
      return {
        symbol: sym,
        price: bookPrice(book),
        change: null,
        abs: null,
        volume: book.volume || 0,
        sector: book.sector,
      }
    })).map((r) => ({
      ...r,
      price: r.price ?? bookPrice(books[r.symbol]),
      volume: r.volume ?? books[r.symbol]?.volume ?? 0,
      sector: r.sector ?? books[r.symbol]?.sector,
    }))
    const withChange = rows.filter((r) => r.change != null)
    const mostActive = [...rows].sort((a, b) => b.volume - a.volume)
    const gainers = [...withChange].sort((a, b) => b.change - a.change)
    const decliners = [...withChange].sort((a, b) => a.change - b.change)
    return { mostActive, gainers, decliners }
  }, [moverRows, symbols, books])

  const compositeSeries = useMemo(() => {
    let points = (compositePoints || []).map((p) => ({
      tick: p.tick,
      value: p.value,
    }))
    const window = TICKS[timeframe]
    if (window != null && points.length > window) {
      points = points.slice(-window)
    }
    return points
  }, [compositePoints, timeframe])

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
