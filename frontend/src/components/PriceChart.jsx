import { useEffect, useRef } from 'react'
import { AreaSeries, createChart, createSeriesMarkers } from 'lightweight-charts'
import { tickToLabel } from '../lib/format'
import { useTheme } from '../theme/ThemeProvider'
import {
  applySeriesData,
  areaSeriesOptions,
  attachResizeObserver,
  baseChartOptions,
  cssVar,
  dedupePoints,
} from './charts/chartTheme'

function nearestTime(times, target) {
  if (!times.length) return null
  let best = times[0]
  let bestDist = Math.abs(best - target)
  for (const t of times) {
    const d = Math.abs(t - target)
    if (d < bestDist) {
      best = t
      bestDist = d
    }
  }
  return best
}

function formatChartTime(t, live) {
  if (live) {
    const d = new Date(Number(t) * 1000)
    if (Number.isNaN(d.getTime())) return String(t)
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
  }
  return tickToLabel(t)
}

function pointTime(p) {
  if (p.wall_ts != null && Number(p.wall_ts) > 1e9) {
    return Math.floor(Number(p.wall_ts))
  }
  if (p.live_seq != null) {
    return Number(p.tick) * 1_000_000 + Number(p.live_seq)
  }
  return Number(p.tick)
}

const EMPTY = []

export default function PriceChart({ series, tick, auctions = EMPTY, halts = EMPTY }) {
  const containerRef = useRef(null)
  const chartRef = useRef(null)
  const lineRef = useRef(null)
  const markersRef = useRef(null)
  const dataStateRef = useRef(null)
  const symbolKeyRef = useRef(null)
  const userZoomedRef = useRef(false)
  const { resolved } = useTheme()

  useEffect(() => {
    if (!containerRef.current) return undefined
    const chart = createChart(containerRef.current, {
      ...baseChartOptions(containerRef.current),
      localization: {
        timeFormatter: (t) => formatChartTime(t, chartRef.current?._obLive),
        priceFormatter: (p) => p.toFixed(2),
      },
      timeScale: {
        ...baseChartOptions(containerRef.current).timeScale,
        tickMarkFormatter: (t) => formatChartTime(t, chartRef.current?._obLive),
      },
    })

    const line = chart.addSeries(AreaSeries, areaSeriesOptions())
    chartRef.current = chart
    lineRef.current = line
    markersRef.current = createSeriesMarkers(line, [])
    dataStateRef.current = null
    userZoomedRef.current = false
    let ignoreRange = 0

    const onRange = () => {
      if (Date.now() < ignoreRange) return
      userZoomedRef.current = true
    }
    chart.timeScale().subscribeVisibleLogicalRangeChange(onRange)
    // Expose a quiet window after programmatic fit/scroll
    chartRef.current = chart
    chart._obQuietZoom = (ms = 400) => {
      ignoreRange = Date.now() + ms
    }

    const detachRo = attachResizeObserver(containerRef.current, chart, 360)

    return () => {
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(onRange)
      detachRo()
      chart.remove()
      chartRef.current = null
      lineRef.current = null
      markersRef.current = null
      dataStateRef.current = null
    }
  }, [resolved])

  useEffect(() => {
    if (!lineRef.current || !series?.points?.length) return
    const live = series.points.some((p) => p.wall_ts != null || p.live_seq != null)
    if (chartRef.current) {
      chartRef.current._obLive = live
      chartRef.current.timeScale().applyOptions({ secondsVisible: live })
    }

    const symbolKey = series.symbol || series.points[0]?.symbol || ''
    const symbolChanged = symbolKeyRef.current !== symbolKey
    if (symbolChanged) {
      symbolKeyRef.current = symbolKey
      dataStateRef.current = null
      userZoomedRef.current = false
    }

    const raw = series.points
      .map((p) => {
        const value = p.mid ?? p.last
        if (value == null) return null
        return { time: pointTime(p), value: Number(value) }
      })
      .filter(Boolean)

    const dedup = dedupePoints(raw)
    applySeriesData(lineRef.current, chartRef.current, dedup, dataStateRef, {
      forceFit: symbolChanged,
      liveScroll: live && !userZoomedRef.current,
    })

    const times = dedup.map((p) => p.time)
    const marks = []
    if (!live) {
      for (const a of auctions) {
        if (a.price == null) continue
        const time = nearestTime(times, a.tick)
        if (time == null) continue
        marks.push({
          time,
          position: a.phase === 'open' ? 'belowBar' : 'aboveBar',
          color: a.phase === 'open' ? cssVar('--ob-bull', '#22C55E') : cssVar('--ob-warn', '#F59E0B'),
          shape: a.phase === 'open' ? 'arrowUp' : 'arrowDown',
          text: a.phase === 'open' ? 'O' : 'C',
        })
      }
      for (const h of halts) {
        const time = nearestTime(times, h.tick)
        if (time == null) continue
        marks.push({
          time,
          position: 'inBar',
          color: cssVar('--ob-bear', '#EF5350'),
          shape: 'circle',
          text: 'H',
        })
      }
      marks.sort((a, b) => a.time - b.time)
    }
    markersRef.current?.setMarkers(marks)
  }, [series, auctions, halts, resolved])

  // Replay scrub only — do not fight live zoom on every snapshot tick
  useEffect(() => {
    if (!chartRef.current || !series?.points?.length || tick == null) return
    const live = series.points.some((p) => p.wall_ts != null || p.live_seq != null)
    if (live) return
    if (userZoomedRef.current) return
    const times = series.points.map(pointTime)
    if (!times.length) return
    const span = Math.max(60, Math.floor(times.length * 0.15))
    const idx = times.findIndex((t) => t >= tick)
    const center = idx < 0 ? times.length - 1 : idx
    const from = times[Math.max(0, center - span)]
    const to = times[Math.min(times.length - 1, center + span)]
    if (from != null && to != null && from < to) {
      try {
        chartRef.current.timeScale().setVisibleRange({ from, to })
      } catch {
        /* ignore */
      }
    }
  }, [tick, series])

  return <div className="chart-root" ref={containerRef} />
}
