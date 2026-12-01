import { useEffect, useRef } from 'react'
import { AreaSeries, createChart } from 'lightweight-charts'
import { useTheme } from '../theme/ThemeProvider'
import EmptyState from './ui/EmptyState'
import Skeleton from './ui/Skeleton'
import {
  applySeriesData,
  areaSeriesOptions,
  attachResizeObserver,
  baseChartOptions,
  dedupePoints,
} from './charts/chartTheme'

function pointTime(p, index) {
  if (p.trading_date && /^\d{4}-\d{2}-\d{2}$/.test(p.trading_date)) {
    return Math.floor(new Date(`${p.trading_date}T16:00:00Z`).getTime() / 1000)
  }
  return 1_700_000_000 + index * 86_400
}

export default function EquityCurveChart({ points = [], loading }) {
  const containerRef = useRef(null)
  const chartRef = useRef(null)
  const seriesRef = useRef(null)
  const dataStateRef = useRef(null)
  const { resolved } = useTheme()

  useEffect(() => {
    if (!containerRef.current) return undefined
    const chart = createChart(containerRef.current, {
      ...baseChartOptions(containerRef.current, { timeVisible: false }),
    })
    const series = chart.addSeries(AreaSeries, areaSeriesOptions())
    chartRef.current = chart
    seriesRef.current = series
    dataStateRef.current = null

    const detachRo = attachResizeObserver(containerRef.current, chart, 220)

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
    const raw = []
    points.forEach((p, i) => {
      if (p.close_mtm == null) return
      raw.push({ time: pointTime(p, i), value: Number(p.close_mtm) })
    })
    const data = dedupePoints(raw)
    applySeriesData(seriesRef.current, chartRef.current, data, dataStateRef)
  }, [points, resolved])

  const showOverlay = (loading && !points.length) || !points.length

  return (
    <div className="ob-chart-frame ob-chart-frame-stable" style={{ minHeight: 220 }}>
      <div className="ob-chart-canvas" ref={containerRef} />
      {showOverlay && (
        <div className="ob-chart-overlay">
          {loading && !points.length ? (
            <Skeleton height="100%" />
          ) : (
            <EmptyState
              title="No Closed Days Yet"
              detail="Equity curve fills from day_summary events as sim days close."
            />
          )}
        </div>
      )}
    </div>
  )
}
