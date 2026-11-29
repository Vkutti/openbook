import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  getLiveSeries,
  getLiveSnapshot,
  getLiveStatus,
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

  const symbols = status?.symbols || snapshot?.symbols || []

  const applySnapshot = useCallback((snap) => {
    setSnapshot(snap)
    setStrategies(snap.strategies || [])
    if (!symbolRef.current && snap.symbols?.length) {
      setSymbol(snap.symbols[0])
    }
  }, [])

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
    let pollTimer = null

    async function bootstrap() {
      setError(null)
      try {
        const st = await getLiveStatus()
        if (cancelled) return
        setStatus(st)
        const sym = symbolRef.current || st.symbols?.[0]
        if (sym) setSymbol(sym)
        const snap = await getLiveSnapshot()
        if (cancelled) return
        applySnapshot(snap)
        if (sym) await refreshSeries(sym)
      } catch (err) {
        if (!cancelled) setError(err.message || 'Live market unavailable')
      }
    }

    bootstrap()

    const ws = new WebSocket(liveSocketUrl())
    wsRef.current = ws
    ws.onopen = () => setConnected(true)
    ws.onclose = () => {
      setConnected(false)
      // Fallback poll if socket drops
      pollTimer = setInterval(async () => {
        try {
          const snap = await getLiveSnapshot()
          applySnapshot(snap)
        } catch {
          /* ignore */
        }
      }, 1000)
    }
    ws.onerror = () => setError('Live stream connection error')
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data)
        if (msg.type === 'meta') {
          setStatus(msg)
        } else if (msg.type === 'snapshot') {
          applySnapshot(msg.snapshot)
        }
      } catch {
        /* ignore */
      }
    }

    const seriesTimer = setInterval(() => {
      if (symbolRef.current) refreshSeries(symbolRef.current)
    }, 2000)

    return () => {
      cancelled = true
      clearInterval(seriesTimer)
      if (pollTimer) clearInterval(pollTimer)
      ws.close()
      wsRef.current = null
    }
  }, [enabled, applySnapshot, refreshSeries])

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

  // Chart expects tick-indexed series; map live points onto seq ticks
  const chartSeries = useMemo(() => {
    if (!series) return null
    return {
      ...series,
      points: (series.points || []).map((p) => ({
        ...p,
        // PriceChart uses tick as x — seq already on points
      })),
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
