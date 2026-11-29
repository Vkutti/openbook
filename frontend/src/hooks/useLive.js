import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  getLiveSeries,
  getLiveSnapshot,
  getLiveStatus,
  getLiveStrategies,
  liveSocketUrl,
} from '../api/client'

export function useLive(enabled) {
  const [status, setStatus] = useState(null)
  const [symbol, setSymbol] = useState(null)
  const [snapshot, setSnapshot] = useState(null)
  const [series, setSeries] = useState(null)
  const [strategies, setStrategies] = useState([])
  const [error, setError] = useState(null)
  const [connected, setConnected] = useState(false)
  const wsRef = useRef(null)
  const symbolRef = useRef(symbol)
  symbolRef.current = symbol

  const symbols = status?.symbols || status?.day?.symbols || snapshot?.symbols || []

  const applySnapshot = useCallback((snap) => {
    if (!snap) return
    setSnapshot(snap)
    if (Array.isArray(snap.strategies) && snap.strategies.length) {
      setStrategies(snap.strategies)
    }
    if (!symbolRef.current && snap.symbols?.length) {
      setSymbol(snap.symbols[0])
    }
  }, [])

  const refreshStrategies = useCallback(async () => {
    try {
      const data = await getLiveStrategies()
      const rows = data?.strategies || []
      if (rows.length) setStrategies(rows)
    } catch {
      /* ignore transient strategy poll errors */
    }
  }, [])

  const refreshSnapshot = useCallback(async () => {
    try {
      const snap = await getLiveSnapshot()
      applySnapshot(snap)
      if (!snap.strategies?.length) await refreshStrategies()
    } catch (err) {
      setError(err.message || 'Failed to load live snapshot')
    }
  }, [applySnapshot, refreshStrategies])

  const refreshSeries = useCallback(async (sym) => {
    if (!sym) return
    try {
      const ser = await getLiveSeries(sym)
      setSeries(ser)
    } catch (err) {
      setError(err.message || 'Failed to load live series')
    }
  }, [])

  useEffect(() => {
    if (!enabled) {
      if (wsRef.current) {
        wsRef.current.close()
        wsRef.current = null
      }
      setConnected(false)
      return
    }

    let cancelled = false

    async function bootstrap() {
      setError(null)
      try {
        const st = await getLiveStatus()
        if (cancelled) return
        setStatus(st)
        const sym =
          symbolRef.current ||
          st.symbols?.[0] ||
          st.day?.symbols?.[0]
        if (sym) setSymbol(sym)
        await refreshSnapshot()
        if (sym) await refreshSeries(sym)
        await refreshStrategies()
      } catch (err) {
        if (!cancelled) setError(err.message || 'Live market unavailable')
      }
    }

    bootstrap()

    const ws = new WebSocket(liveSocketUrl())
    wsRef.current = ws
    ws.onopen = () => {
      setConnected(true)
      setError(null)
    }
    ws.onclose = () => setConnected(false)
    // Don't sticky-fail the desk on WS hiccups — HTTP polling keeps books fresh.
    ws.onerror = () => setConnected(false)
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data)
        if (msg.type === 'meta') {
          setStatus((prev) => ({ ...(prev || {}), ...msg }))
        } else if (msg.type === 'snapshot') {
          applySnapshot(msg.snapshot)
        }
        // type:event is handled via periodic HTTP snapshot refresh (full book rebuild)
      } catch {
        /* ignore */
      }
    }

    // Keep desk + agent radar fresh (WS only streams raw events, not full snapshots)
    const snapTimer = setInterval(() => {
      if (!cancelled) refreshSnapshot()
    }, 1500)
    const stratTimer = setInterval(() => {
      if (!cancelled) refreshStrategies()
    }, 3000)
    const seriesTimer = setInterval(() => {
      if (symbolRef.current) refreshSeries(symbolRef.current)
    }, 2000)

    return () => {
      cancelled = true
      clearInterval(snapTimer)
      clearInterval(stratTimer)
      clearInterval(seriesTimer)
      ws.close()
      wsRef.current = null
    }
  }, [enabled, applySnapshot, refreshSeries, refreshSnapshot, refreshStrategies])

  useEffect(() => {
    if (enabled && symbol) refreshSeries(symbol)
  }, [symbol, enabled, refreshSeries])

  const book = snapshot?.books?.[symbol] || null
  const lastPrice = book?.mid ?? book?.last ?? null

  const referencePrice = useMemo(() => {
    const pts = series?.points || []
    if (!pts.length) return null
    const first = pts.find((p) => p.mid != null || p.last != null)
    return first?.mid ?? first?.last ?? null
  }, [series])

  const change =
    referencePrice && lastPrice != null ? lastPrice / referencePrice - 1 : null

  const chartSeries = useMemo(() => {
    if (!series) return null
    return {
      ...series,
      points: (series.points || []).map((p) => ({ ...p })),
    }
  }, [series])

  return {
    status,
    symbol,
    setSymbol,
    symbols,
    snapshot,
    series: chartSeries,
    strategies,
    book,
    lastPrice,
    change,
    tick: snapshot?.tick ?? 0,
    connected,
    error,
    phase: book?.session_phase || snapshot?.phase || 'continuous',
  }
}
