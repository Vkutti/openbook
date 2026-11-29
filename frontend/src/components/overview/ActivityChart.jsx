import { useEffect, useRef } from 'react'
import {
  ColorType,
  CrosshairMode,
  LineSeries,
  createChart,
} from 'lightweight-charts'
import { useTheme } from '../../theme/ThemeProvider'
import { tickToLabel } from '../../lib/format'
import EmptyState from '../ui/EmptyState'
import Skeleton from '../ui/Skeleton'

export default function ActivityChart({ points = [], loading, error }) {
  const containerRef = useRef(null)
  const chartRef = useRef(null)
  const seriesRef = useRef(null)
  const { resolved } = useTheme()

  useEffect(() => {
    if (!containerRef.current) return undefined

    const chart = createChart(containerRef.current, {
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: getComputedStyle(document.documentElement)
          .getPropertyValue('--ob-chart-text')
          .trim(),
        fontFamily: 'JetBrains Mono, monospace',
        fontSize: 11,
      },
      localization: {
        timeFormatter: (t) => tickToLabel(t),
        priceFormatter: (p) => p.toFixed(2),
      },
      grid: {
        vertLines: {
          color: getComputedStyle(document.documentElement)
            .getPropertyValue('--ob-chart-grid')
            .trim(),
        },
        horzLines: {
          color: getComputedStyle(document.documentElement)
            .getPropertyValue('--ob-chart-grid')
            .trim(),
        },
      },
      rightPriceScale: {
        borderColor: getComputedStyle(document.documentElement)
          .getPropertyValue('--ob-border')
          .trim(),
        scaleMargins: { top: 0.1, bottom: 0.12 },
      },
      timeScale: {
        borderColor: getComputedStyle(document.documentElement)
          .getPropertyValue('--ob-border')
          .trim(),
        timeVisible: true,
        secondsVisible: false,
        tickMarkFormatter: (t) => tickToLabel(t),
      },
      crosshair: {
        mode: CrosshairMode.Magnet,
        vertLine: {
          color: getComputedStyle(document.documentElement)
            .getPropertyValue('--ob-chart')
            .trim(),
          labelBackgroundColor: getComputedStyle(document.documentElement)
            .getPropertyValue('--ob-elevated')
            .trim(),
        },
        horzLine: {
          color: getComputedStyle(document.documentElement)
            .getPropertyValue('--ob-chart-secondary')
            .trim(),
          labelBackgroundColor: getComputedStyle(document.documentElement)
            .getPropertyValue('--ob-elevated')
            .trim(),
        },
      },
      width: containerRef.current.clientWidth,
      height: containerRef.current.clientHeight || 320,
    })

    const series = chart.addSeries(LineSeries, {
      color: getComputedStyle(document.documentElement)
        .getPropertyValue('--ob-chart')
        .trim(),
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
          height: containerRef.current.clientHeight || 320,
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
    let last = -1
    for (const p of points) {
      if (p.tick <= last || p.value == null) continue
      data.push({ time: p.tick, value: Number(p.value) })
      last = p.tick
    }
    seriesRef.current.setData(data)
    chartRef.current?.timeScale().fitContent()
  }, [points, resolved])

  if (loading && !points.length) {
    return (
      <div className="ob-chart-frame">
        <Skeleton height="100%" />
      </div>
    )
  }

  if (error && !points.length) {
    return (
      <div className="ob-chart-frame">
        <EmptyState title="Chart unavailable" detail={error} />
      </div>
    )
  }

  if (!points.length) {
    return (
      <div className="ob-chart-frame">
        <EmptyState
          title="Waiting for market data"
          detail="Composite mid series appears once live books publish prices."
        />
      </div>
    )
  }

  return <div className="ob-chart-frame" ref={containerRef} />
}
