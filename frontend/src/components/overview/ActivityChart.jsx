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
        timeFormatter: (t) => formatAxisTime(t, chartRef.current?._obLive),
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
        tickMarkFormatter: (t) => formatAxisTime(t, chartRef.current?._obLive),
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
    const live = points.some((p) => Number(p.tick) > 1e9)
    if (chartRef.current) {
      chartRef.current._obLive = live
      chartRef.current.timeScale().applyOptions({ secondsVisible: live })
    }
    const data = []
    let last = -Infinity
    for (const p of points) {
      if (p.value == null) continue
      const t = Number(p.tick)
      if (t < last) continue
      if (t === last && data.length) {
        data[data.length - 1] = { time: t, value: Number(p.value) }
        continue
      }
      data.push({ time: t, value: Number(p.value) })
      last = t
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
