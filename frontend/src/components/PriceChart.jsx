import { useEffect, useRef } from 'react'
import {
  createChart,
  ColorType,
  CrosshairMode,
  LineSeries,
  createSeriesMarkers,
} from 'lightweight-charts'
import { tickToLabel } from '../lib/format'
import { useTheme } from '../theme/ThemeProvider'

function cssVar(name, fallback) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return v || fallback
}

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

export default function PriceChart({ series, tick, auctions = [], halts = [] }) {
  const containerRef = useRef(null)
  const chartRef = useRef(null)
  const lineRef = useRef(null)
  const markersRef = useRef(null)
  const { resolved } = useTheme()

  useEffect(() => {
    if (!containerRef.current) return undefined
    const chart = createChart(containerRef.current, {
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: cssVar('--ob-chart-text', '#8493A5'),
        fontFamily: 'JetBrains Mono, monospace',
        fontSize: 11,
        attributionLogo: false,
      },
      localization: {
        timeFormatter: (t) => tickToLabel(t),
        priceFormatter: (p) => p.toFixed(2),
      },
      grid: {
        vertLines: { color: cssVar('--ob-chart-grid', '#1A2531') },
        horzLines: { color: cssVar('--ob-chart-grid', '#1A2531') },
      },
      rightPriceScale: {
        borderColor: cssVar('--ob-border', '#263442'),
        scaleMargins: { top: 0.12, bottom: 0.12 },
      },
      timeScale: {
        borderColor: cssVar('--ob-border', '#263442'),
        timeVisible: true,
        secondsVisible: false,
        tickMarkFormatter: (t) => tickToLabel(t),
      },
      crosshair: {
        mode: CrosshairMode.Magnet,
        vertLine: {
          color: cssVar('--ob-chart', '#3B82F6'),
          labelBackgroundColor: cssVar('--ob-elevated', '#1A2531'),
        },
        horzLine: {
          color: cssVar('--ob-chart', '#3B82F6'),
          labelBackgroundColor: cssVar('--ob-elevated', '#1A2531'),
        },
      },
      autoSize: true,
      width: containerRef.current.clientWidth || undefined,
      height: Math.max(containerRef.current.clientHeight || 0, 200) || 280,
    })

    const line = chart.addSeries(LineSeries, {
      color: cssVar('--ob-chart', '#3B82F6'),
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: true,
    })

    chartRef.current = chart
    lineRef.current = line
    markersRef.current = createSeriesMarkers(line, [])

    let raf = 0
    const ro = new ResizeObserver(() => {
      if (!containerRef.current) return
      cancelAnimationFrame(raf)
      raf = requestAnimationFrame(() => {
        if (!containerRef.current || !chartRef.current) return
        chart.applyOptions({
          width: containerRef.current.clientWidth,
          height: containerRef.current.clientHeight || 360,
        })
      })
    })
    ro.observe(containerRef.current)

    return () => {
      cancelAnimationFrame(raf)
      ro.disconnect()
      chart.remove()
      chartRef.current = null
      lineRef.current = null
      markersRef.current = null
    }
  }, [resolved])

  useEffect(() => {
    if (!lineRef.current || !series?.points?.length) return
    const data = series.points
      .map((p) => {
        const value = p.mid ?? p.last
        if (value == null) return null
        return { time: p.tick, value: Number(value) }
      })
      .filter(Boolean)

    const dedup = []
    let lastT = -1
    for (const pt of data) {
      if (pt.time <= lastT) continue
      dedup.push(pt)
      lastT = pt.time
    }
    lineRef.current.setData(dedup)
    const times = dedup.map((p) => p.time)

    const marks = []
    for (const a of auctions) {
      if (a.price == null) continue
      const time = nearestTime(times, a.tick)
      if (time == null) continue
      marks.push({
        time,
        position: a.phase === 'open' ? 'belowBar' : 'aboveBar',
        color: a.phase === 'open' ? cssVar('--ob-bull', '#22C55E') : cssVar('--ob-chart-secondary', '#A78BFA'),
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
    markersRef.current?.setMarkers(marks)
    chartRef.current?.timeScale().fitContent()
  }, [series, auctions, halts, resolved])

  useEffect(() => {
    if (!chartRef.current || tick == null) return
    const pts = series?.points || []
    if (!pts.length) return
    const span = Math.max(60, Math.floor(pts.length * 0.15))
    const times = pts.map((p) => p.tick)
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
