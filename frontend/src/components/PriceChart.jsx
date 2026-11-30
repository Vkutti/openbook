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

function formatChartTime(t, live) {
  if (live) {
    const d = new Date(Number(t) * 1000)
    if (Number.isNaN(d.getTime())) return String(t)
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
  }
  return tickToLabel(t)
}

/** Chart x-axis: wall-clock seconds for live pulse points; sim tick for batch. */
function pointTime(p) {
  if (p.wall_ts != null && Number(p.wall_ts) > 1e9) {
    return Math.floor(Number(p.wall_ts))
  }
  // live_seq gives unique ascending times within the same sim minute
  if (p.live_seq != null) {
    return Number(p.tick) * 1_000_000 + Number(p.live_seq)
  }
  return Number(p.tick)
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
        timeFormatter: (t) => formatChartTime(t, chartRef.current?._obLive),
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
        tickMarkFormatter: (t) => formatChartTime(t, chartRef.current?._obLive),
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
    const live = series.points.some((p) => p.wall_ts != null || p.live_seq != null)
    if (chartRef.current) {
      chartRef.current._obLive = live
      chartRef.current.timeScale().applyOptions({ secondsVisible: live })
    }

    const data = series.points
      .map((p) => {
        const value = p.mid ?? p.last
        if (value == null) return null
        return { time: pointTime(p), value: Number(value) }
      })
      .filter(Boolean)

    // Keep ascending unique times; same-second live prints replace the tip so the line moves
    const dedup = []
    let lastT = -Infinity
    for (const pt of data) {
      if (pt.time < lastT) continue
      if (pt.time === lastT && dedup.length) {
        dedup[dedup.length - 1] = pt
        continue
      }
      dedup.push(pt)
      lastT = pt.time
    }
    lineRef.current.setData(dedup)
    const times = dedup.map((p) => p.time)

    const marks = []
    // Auction/halt ticks are sim minutes; only place markers when the x-axis is tick-based
    if (!live) {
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
    }
    markersRef.current?.setMarkers(marks)
    chartRef.current?.timeScale().fitContent()
  }, [series, auctions, halts, resolved])

  useEffect(() => {
    if (!chartRef.current || !series?.points?.length) return
    const live = series.points.some((p) => p.wall_ts != null || p.live_seq != null)
    const times = series.points.map(pointTime)
    if (!times.length) return
    if (live) {
      // Show a trailing live window (~2 minutes of wall seconds, or all points)
      const span = Math.min(120, Math.max(30, times.length))
      const from = times[Math.max(0, times.length - span)]
      const to = times[times.length - 1]
      if (from != null && to != null && from < to) {
        try {
          chartRef.current.timeScale().setVisibleRange({ from, to })
        } catch {
          /* ignore */
        }
      }
      return
    }
    if (tick == null) return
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
