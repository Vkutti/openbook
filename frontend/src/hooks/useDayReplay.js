import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  getDay,
  getDaySeries,
  getDaySnapshot,
  getDaySummary,
} from '../api/client'

const SPEEDS = [1, 2, 4, 8, 16, 32]

/**
 * Scrub / auto-play a live trading day from /days/{date} endpoints.
 * Used for the closed-market after-hours replay experience.
 */
export function useDayReplay(tradingDate, { autoPlay = false, defaultSpeed = 16 } = {}) {
  const [meta, setMeta] = useState(null)
  const [summary, setSummary] = useState(null)
  const [symbol, setSymbol] = useState(null)
  const [tick, setTick] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(defaultSpeed)
  const [series, setSeries] = useState(null)
  const [snapshot, setSnapshot] = useState(null)
  const [strategies, setStrategies] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const snapReq = useRef(0)
  const playRef = useRef(null)
  const autoStarted = useRef(false)

  const minTick = meta?.min_tick ?? 0
  const maxTick = meta?.max_tick ?? 0
  const symbols = meta?.symbols || []

  const loadDay = useCallback(async (date) => {
    if (!date) return
    setBusy(true)
    setError(null)
    setPlaying(false)
    autoStarted.current = false
    try {
      const m = await getDay(date)
      const sym = m.symbols?.[0]
      const start = m.min_tick ?? 0
      const [ser, snap, sum] = await Promise.all([
        sym ? getDaySeries(date, sym) : Promise.resolve(null),
        getDaySnapshot(date, start),
        getDaySummary(date).catch(() => ({ available: false, strategies: [], symbols: {} })),
      ])
      setMeta(m)
      setSymbol(sym)
      setTick(start)
      setSeries(ser)
      setSnapshot(snap)
      setSummary(sum?.available === false ? null : sum)
      setStrategies(
        (sum?.available === false ? null : sum)?.strategies || snap?.strategies || [],
      )
    } catch (err) {
      setError(err.message || 'Failed to load session day')
    } finally {
      setBusy(false)
    }
  }, [])

  useEffect(() => {
    if (tradingDate) loadDay(tradingDate)
  }, [tradingDate, loadDay])

  useEffect(() => {
    if (autoPlay && meta && !autoStarted.current && maxTick > minTick) {
      autoStarted.current = true
      setPlaying(true)
    }
  }, [autoPlay, meta, maxTick, minTick])

  const seekTo = useCallback(
    async (nextTick, { silent = false } = {}) => {
      if (!tradingDate || meta == null) return
      const clamped = Math.max(minTick, Math.min(maxTick, Math.round(nextTick)))
      setTick(clamped)
      const req = ++snapReq.current
      if (!silent) setBusy(true)
      try {
        const snap = await getDaySnapshot(tradingDate, clamped)
        if (req !== snapReq.current) return
        setSnapshot(snap)
        if (snap.strategies) setStrategies(snap.strategies)
      } catch (err) {
        if (req === snapReq.current) setError(err.message || 'Seek failed')
      } finally {
        if (!silent && req === snapReq.current) setBusy(false)
      }
    },
    [tradingDate, meta, minTick, maxTick],
  )

  const loadSymbol = useCallback(
    async (sym) => {
      if (!tradingDate || !sym) return
      setBusy(true)
      try {
        const ser = await getDaySeries(tradingDate, sym)
        setSymbol(sym)
        setSeries(ser)
      } catch (err) {
        setError(err.message || 'Failed to load symbol')
      } finally {
        setBusy(false)
      }
    },
    [tradingDate],
  )

  useEffect(() => {
    if (!playing) {
      if (playRef.current) {
        clearInterval(playRef.current)
        playRef.current = null
      }
      return undefined
    }
    playRef.current = setInterval(() => {
      setTick((t) => {
        const step = Math.max(1, Math.round(speed / 2))
        const next = t + step
        if (next >= maxTick) {
          setPlaying(false)
          return maxTick
        }
        return next
      })
    }, 120)
    return () => {
      if (playRef.current) clearInterval(playRef.current)
    }
  }, [playing, speed, maxTick])

  useEffect(() => {
    if (!tradingDate || meta == null) return undefined
    const handle = setTimeout(() => seekTo(tick, { silent: true }), playing ? 80 : 40)
    return () => clearTimeout(handle)
  }, [tick, tradingDate, meta, seekTo, playing])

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

  return {
    meta,
    summary,
    symbol,
    setSymbol: loadSymbol,
    symbols,
    tick,
    seekTo,
    playing,
    setPlaying,
    speed,
    setSpeed,
    speeds: SPEEDS,
    series,
    snapshot,
    strategies,
    book,
    lastPrice,
    change,
    minTick,
    maxTick,
    busy,
    error,
    tradingDate,
  }
}
