import { useEffect, useRef } from 'react'
import { AreaSeries, createChart } from 'lightweight-charts'
import { useTheme } from '../../theme/ThemeProvider'
import { tickToLabel } from '../../lib/format'
import EmptyState from '../ui/EmptyState'
import Skeleton from '../ui/Skeleton'
import {
  applySeriesData,
  areaSeriesOptions,
  attachResizeObserver,
  baseChartOptions,
  dedupePoints,
} from '../charts/chartTheme'

function formatAxisTime(t, live) {
  if (live) {
    const d = new Date(Number(t) * 1000)
    if (Number.isNaN(d.getTime())) return String(t)
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
  }
  return tickToLabel(t)
}

export default function ActivityChart({ points = [], loading, error }) {
  const containerRef = useRef(null)
  const chartRef = useRef(null)
  const seriesRef = useRef(null)
  const dataStateRef = useRef(null)
  const { resolved } = useTheme()

  useEffect(() => {
    if (!containerRef.current) return undefined

    const chart = createChart(containerRef.current, {
      ...baseChartOptions(containerRef.current, { timeVisible: true }),
      localization: {
        timeFormatter: (t) => formatAxisTime(t, chartRef.current?._obLive),
        priceFormatter: (p) => p.toFixed(2),
      },
      timeScale: {
        ...baseChartOptions(containerRef.current).timeScale,
        tickMarkFormatter: (t) => formatAxisTime(t, chartRef.current?._obLive),
      },
    })

    const series = chart.addSeries(AreaSeries, areaSeriesOptions())
    chartRef.current = chart
    seriesRef.current = series
    dataStateRef.current = null

    const detachRo = attachResizeObserver(containerRef.current, chart, 320)

    return () => {
      detachRo()
      chart.remove()
      chartRef.current = null
      seriesRef.current = null
      dataStateRef.current = null
    }
  }, [resolved])

  useEffect(() => {
    if (!seriesRef.current || !chartRef.current) return
    const live = points.some((p) => Number(p.tick) > 1e9)
    chartRef.current._obLive = live
    chartRef.current.timeScale().applyOptions({ secondsVisible: live })

    const raw = []
    for (const p of points) {
      if (p.value == null) continue
      raw.push({ time: Number(p.tick), value: Number(p.value) })
    }
    const data = dedupePoints(raw)
    applySeriesData(seriesRef.current, chartRef.current, data, dataStateRef, {
      liveScroll: live,
    })
  }, [points, resolved])

  const showOverlay = (loading && !points.length) || (error && !points.length) || !points.length

  return (
    <div className="ob-chart-frame ob-chart-frame-stable">
      <div className="ob-chart-canvas" ref={containerRef} />
      {showOverlay && (
        <div className="ob-chart-overlay">
          {loading && !points.length ? (
            <Skeleton height="100%" />
          ) : error && !points.length ? (
            <EmptyState title="Chart Unavailable" detail={error} />
          ) : (
            <EmptyState
              title="Waiting for Market Data"
              detail="Composite mid series appears once live books publish prices."
            />
          )}
        </div>
      )}
    </div>
  )
}
