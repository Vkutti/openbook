import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  getHealth,
  getLiveComposite,
  getLiveEconomy,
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
  const [economy, setEconomy] = useState(null)
  const [strategies, setStrategies] = useState([])
  const [compositePoints, setCompositePoints] = useState([])
  const [moverRows, setMoverRows] = useState([])
  const [seriesBySymbol, setSeriesBySymbol] = useState({})
  const [featuredSymbols, setFeaturedSymbols] = useState([])
  const [timeframe, setTimeframe] = useState('24H')
  const [newsFilter, setNewsFilter] = useState('all')
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [updatedAt, setUpdatedAt] = useState(null)

  const refresh = useCallback(async ({ soft = false } = {}) => {
    if (!soft) setLoading(true)
    try {
      const h = await getHealth()
      setHealth(h)

      const [sess, st, snap, composite, econ] = await Promise.all([
        getSession().catch(() => null),
        getLiveStatus().catch(() => null),
        getLiveSnapshot(40, 60).catch(() => null),
        getLiveComposite().catch(() => null),
        getLiveEconomy().catch(() => null),
      ])
      setSession(sess)
      setLive(st)
      setEconomy(econ?.economy || null)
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

      const books = snap?.books || {}
      const movers = (composite?.movers?.length ? composite.movers : snap?.movers) || []
      const ranked = [...movers]
        .map((m) => ({
          ...m,
          price: m.price ?? bookPrice(books[m.symbol]),
          volume: m.volume ?? books[m.symbol]?.volume ?? 0,
          score: Math.abs(Number(m.change) || 0) * 1000 + Number(m.volume || 0),
        }))
        .filter((m) => m.symbol && bookPrice(books[m.symbol]) != null)
        .sort((a, b) => b.score - a.score)
      const picks = ranked.slice(0, 6).map((m) => m.symbol)
      if (!picks.length) {
        picks.push(...(snap?.symbols || []).slice(0, 6))
      }
      setFeaturedSymbols(picks)

      if (picks.length) {
        const seriesRows = await Promise.all(
          picks.map((sym) => getLiveSeries(sym).catch(() => null)),
        )
        const next = {}
        seriesRows.forEach((row, i) => {
          if (row) next[picks[i]] = row
        })
        setSeriesBySymbol((prev) => ({ ...prev, ...next }))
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
    const rows = (moverRows.length
      ? moverRows
      : symbols.map((sym) => {
          const book = books[sym] || {}
          return {
            symbol: sym,
            price: bookPrice(book),
            change: null,
            abs: null,
            volume: book.volume || 0,
            sector: book.sector,
          }
        })
    ).map((r) => ({
      ...r,
      price: r.price ?? bookPrice(books[r.symbol]),
      volume: r.volume ?? books[r.symbol]?.volume ?? 0,
      sector: r.sector ?? books[r.symbol]?.sector,
    }))
    const withChange = rows.filter((r) => r.change != null)
    const mostActive = [...rows].sort((a, b) => b.volume - a.volume)
    const gainers = [...withChange].sort((a, b) => b.change - a.change)
    const decliners = [...withChange].sort((a, b) => a.change - b.change)
    return { mostActive, gainers, decliners, rows }
  }, [moverRows, symbols, books])

  const tickerRows = useMemo(() => {
    const bySym = Object.fromEntries(movers.rows.map((r) => [r.symbol, r]))
    const ordered = symbols.length
      ? symbols.map((sym) => bySym[sym]).filter(Boolean)
      : movers.rows
    return ordered
      .filter((r) => r.price != null)
      .map((r) => ({
        symbol: r.symbol,
        price: r.price,
        change: r.change,
        sector: r.sector,
      }))
  }, [movers.rows, symbols])

  const featuredSlides = useMemo(() => {
    const bySym = Object.fromEntries(movers.rows.map((r) => [r.symbol, r]))
    return featuredSymbols
      .map((sym) => {
        const row = bySym[sym] || {}
        return {
          symbol: sym,
          price: row.price ?? bookPrice(books[sym]),
          change: row.change ?? null,
          sector: row.sector ?? books[sym]?.sector,
        }
      })
      .filter((s) => s.symbol)
  }, [featuredSymbols, movers.rows, books])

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

  const headlines = useMemo(() => {
    const rows = [...(snapshot?.headlines || [])].reverse()
    return rows.map((h) => ({
      ...h,
      source: (h.source || h.kind || 'headline').toLowerCase(),
    }))
  }, [snapshot])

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
    }))
  }, [snapshot])

  return {
    loading,
    error,
    health,
    session,
    live,
    snapshot,
    economy,
    strategies,
    metrics,
    movers,
    tickerRows,
    featuredSlides,
    seriesBySymbol,
    compositeSeries,
    headlines,
    executions,
    timeframe,
    setTimeframe,
    timeframes: Object.keys(TICKS),
    newsFilter,
    setNewsFilter,
    updatedAt,
    refresh,
    connected: Boolean(health?.ok),
  }
}
