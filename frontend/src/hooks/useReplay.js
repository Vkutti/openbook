import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  getRun,
  getSeries,
  getSnapshot,
  getStrategies,
  listRuns,
} from '../api/client'

const SPEEDS = [1, 2, 4, 8, 16, 32]

export function useReplay() {
  const [runs, setRuns] = useState([])
  const [runsError, setRunsError] = useState(null)
  const [loadingRuns, setLoadingRuns] = useState(true)

  const [runId, setRunId] = useState(null)
  const [meta, setMeta] = useState(null)
  const [symbol, setSymbol] = useState(null)
  const [tick, setTick] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(8)

  const [series, setSeries] = useState(null)
  const [snapshot, setSnapshot] = useState(null)
  const [strategies, setStrategies] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  const snapReq = useRef(0)
  const playRef = useRef(null)

  const minTick = meta?.min_tick ?? 0
  const maxTick = meta?.max_tick ?? 0

  const refreshRuns = useCallback(async () => {
    setLoadingRuns(true)
    setRunsError(null)
    try {
      const data = await listRuns()
      const sorted = [...data].sort((a, b) =>
        String(b.created_at || b.run_id).localeCompare(String(a.created_at || a.run_id)),
      )
      setRuns(sorted)
      if (!runId && sorted.length) {
        setRunId(sorted[0].run_id)
      }
    } catch (err) {
      setRunsError(err.message || 'Failed to load runs')
    } finally {
      setLoadingRuns(false)
    }
  }, [runId])

  useEffect(() => {
    refreshRuns()
  }, [refreshRuns])

  const loadRun = useCallback(async (id, preferredSymbol) => {
    if (!id) return
    setBusy(true)
    setError(null)
    setPlaying(false)
    try {
      const m = await getRun(id)
      const sym = preferredSymbol && m.symbols?.includes(preferredSymbol)
        ? preferredSymbol
        : m.symbols?.[0]
      const start = m.min_tick ?? 0
      const [ser, snap, strat] = await Promise.all([
        getSeries(id, sym),
        getSnapshot(id, start),
        getStrategies(id, start),
      ])
      setMeta(m)
      setSymbol(sym)
      setTick(start)
      setSeries(ser)
      setSnapshot(snap)
      setStrategies(strat.strategies || [])
    } catch (err) {
      setError(err.message || 'Failed to load run')
    } finally {
      setBusy(false)
    }
  }, [])

  useEffect(() => {
    if (runId) loadRun(runId, symbol)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId])

  const loadSymbol = useCallback(
    async (sym) => {
      if (!runId || !sym) return
      setBusy(true)
      setError(null)
      try {
        const ser = await getSeries(runId, sym)
        setSymbol(sym)
        setSeries(ser)
      } catch (err) {
        setError(err.message || 'Failed to load symbol')
      } finally {
        setBusy(false)
      }
    },
    [runId],
  )

  const seekTo = useCallback(
    async (nextTick, { silent = false } = {}) => {
      if (!runId || meta == null) return
      const clamped = Math.max(minTick, Math.min(maxTick, Math.round(nextTick)))
      setTick(clamped)
      const req = ++snapReq.current
      if (!silent) setBusy(true)
      try {
        const [snap, strat] = await Promise.all([
          getSnapshot(runId, clamped),
          getStrategies(runId, clamped),
        ])
        if (req !== snapReq.current) return
        setSnapshot(snap)
        setStrategies(strat.strategies || [])
      } catch (err) {
        if (req === snapReq.current) setError(err.message || 'Seek failed')
      } finally {
        if (!silent && req === snapReq.current) setBusy(false)
      }
    },
    [runId, meta, minTick, maxTick],
  )

  useEffect(() => {
    if (!playing) {
      if (playRef.current) {
        clearInterval(playRef.current)
        playRef.current = null
      }
      return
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
    if (!runId || meta == null) return
    const handle = setTimeout(() => {
      seekTo(tick, { silent: true })
    }, playing ? 80 : 40)
    return () => clearTimeout(handle)
  }, [tick, runId, meta, seekTo, playing])

  const book = snapshot?.books?.[symbol] || null

  const referencePrice = useMemo(() => {
    const pts = series?.points || []
    if (!pts.length) return null
    const first = pts.find((p) => p.mid != null || p.last != null)
    return first?.mid ?? first?.last ?? null
  }, [series])

  const lastPrice = book?.mid ?? book?.last ?? null
  const change = referencePrice && lastPrice != null ? lastPrice / referencePrice - 1 : null

  return {
    runs,
    loadingRuns,
    runsError,
    refreshRuns,
    runId,
    setRunId,
    meta,
    symbol,
    setSymbol: loadSymbol,
    symbols: meta?.symbols || [],
    tick,
    setTick,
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
  }
}
