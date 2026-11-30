import { useEffect, useRef } from 'react'
import {
  ColorType,
  CrosshairMode,
  LineSeries,
  createChart,
} from 'lightweight-charts'
import { useTheme } from '../theme/ThemeProvider'
import EmptyState from './ui/EmptyState'
import Skeleton from './ui/Skeleton'

function cssVar(name, fallback) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return v || fallback
}

/** Map trading_date YYYY-MM-DD → unix seconds for lightweight-charts. */
function pointTime(p, index) {
  if (p.trading_date && /^\d{4}-\d{2}-\d{2}$/.test(p.trading_date)) {
    return Math.floor(new Date(`${p.trading_date}T16:00:00Z`).getTime() / 1000)
  }
  // Fallback: synthetic ascending day index
  return 1_700_000_000 + index * 86_400
}

export default function EquityCurveChart({ points = [], loading }) {
  const containerRef = useRef(null)
  const chartRef = useRef(null)
  const seriesRef = useRef(null)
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
        timeVisible: false,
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
      width: containerRef.current.clientWidth,
      height: containerRef.current.clientHeight || 240,
    })
    const series = chart.addSeries(LineSeries, {
      color: cssVar('--ob-chart-secondary', '#A78BFA'),
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: true,
    })
    chartRef.current = chart
    seriesRef.current = series

    let raf = 0
    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(raf)
      raf = requestAnimationFrame(() => {
        if (!containerRef.current || !chartRef.current) return
        chart.applyOptions({
          width: containerRef.current.clientWidth,
          height: containerRef.current.clientHeight || 240,
        })
      })
    })
    ro.observe(containerRef.current)

    return () => {
      cancelAnimationFrame(raf)
      ro.disconnect()
      chart.remove()
      chartRef.current = null
      seriesRef.current = null
    }
  }, [resolved])

  useEffect(() => {
    if (!seriesRef.current) return
    const data = []
    let last = -Infinity
    points.forEach((p, i) => {
      if (p.close_mtm == null) return
      const t = pointTime(p, i)
      if (t < last) return
      if (t === last && data.length) {
        data[data.length - 1] = { time: t, value: Number(p.close_mtm) }
        return
      }
      data.push({ time: t, value: Number(p.close_mtm) })
      last = t
    })
    seriesRef.current.setData(data)
    chartRef.current?.timeScale().fitContent()
  }, [points, resolved])

  if (loading && !points.length) {
    return (
      <div className="ob-chart-frame" style={{ minHeight: 220 }}>
        <Skeleton height="100%" />
      </div>
    )
  }

  if (!points.length) {
    return (
      <div className="ob-chart-frame" style={{ minHeight: 220 }}>
        <EmptyState
          title="No closed days yet"
          detail="Equity curve fills from day_summary events as sim days close."
        />
      </div>
    )
  }

  return <div className="ob-chart-frame" style={{ minHeight: 220 }} ref={containerRef} />
}
