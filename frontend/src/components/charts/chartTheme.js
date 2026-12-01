import { ColorType, CrosshairMode } from 'lightweight-charts'

export function cssVar(name, fallback) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return v || fallback
}

export function baseChartOptions(container, { timeVisible = true, secondsVisible = false } = {}) {
  const grid = cssVar('--ob-chart-grid', '#1c2028')
  const border = cssVar('--ob-border', '#2a2f3a')
  const text = cssVar('--ob-chart-text', '#8b93a1')
  const cross = cssVar('--ob-muted', '#8b93a1')
  const labelBg = cssVar('--ob-elevated', '#181b22')

  return {
    layout: {
      background: { type: ColorType.Solid, color: 'transparent' },
      textColor: text,
      fontFamily: 'JetBrains Mono, monospace',
      fontSize: 11,
      attributionLogo: false,
    },
    grid: {
      vertLines: { color: grid, style: 0 },
      horzLines: { color: grid, style: 0 },
    },
    rightPriceScale: {
      borderColor: border,
      scaleMargins: { top: 0.1, bottom: 0.08 },
    },
    timeScale: {
      borderColor: border,
      timeVisible,
      secondsVisible,
    },
    crosshair: {
      mode: CrosshairMode.Normal,
      vertLine: {
        color: cross,
        width: 1,
        style: 2,
        labelBackgroundColor: labelBg,
      },
      horzLine: {
        color: cross,
        width: 1,
        style: 2,
        labelBackgroundColor: labelBg,
      },
    },
    width: container?.clientWidth || undefined,
    height: Math.max(container?.clientHeight || 0, 200) || 280,
  }
}

export function areaSeriesOptions() {
  return {
    lineColor: cssVar('--ob-chart', '#f5f7fa'),
    topColor: cssVar('--ob-chart-fill', 'rgba(245,247,250,0.14)'),
    bottomColor: 'rgba(245,247,250,0)',
    lineWidth: 2,
    priceLineVisible: true,
    priceLineColor: cssVar('--ob-faint', '#5c6573'),
    priceLineWidth: 1,
    priceLineStyle: 2,
    lastValueVisible: true,
    crosshairMarkerVisible: true,
    crosshairMarkerRadius: 3,
  }
}

/** Observe container size; ResizeObserver only (no autoSize). */
export function attachResizeObserver(container, chart, minHeight = 240) {
  let raf = 0
  const ro = new ResizeObserver(() => {
    if (!container || !chart) return
    cancelAnimationFrame(raf)
    raf = requestAnimationFrame(() => {
      chart.applyOptions({
        width: container.clientWidth,
        height: container.clientHeight || minHeight,
      })
    })
  })
  ro.observe(container)
  return () => {
    cancelAnimationFrame(raf)
    ro.disconnect()
  }
}

/** Deduplicate ascending {time,value} points. */
export function dedupePoints(points) {
  const out = []
  let lastT = -Infinity
  for (const pt of points) {
    if (pt == null || pt.time == null || pt.value == null) continue
    const t = pt.time
    if (t < lastT) continue
    if (t === lastT && out.length) {
      out[out.length - 1] = pt
      continue
    }
    out.push(pt)
    lastT = t
  }
  return out
}

/**
 * Apply series data without resetting zoom every poll.
 * Fits once when symbol/series identity changes or first non-empty load.
 * Live tip: prefers update() when only the last point advances.
 */
export function applySeriesData(series, chart, data, stateRef, { forceFit = false, liveScroll = false } = {}) {
  if (!series || !chart) return
  const prev = stateRef.current
  const nextLen = data.length
  const nextTip = nextLen ? data[nextLen - 1] : null
  const nextFirst = nextLen ? data[0] : null

  const sameHead =
    prev &&
    prev.firstTime === nextFirst?.time &&
    prev.len > 0 &&
    nextLen >= prev.len - 2

  if (
    sameHead &&
    nextLen === prev.len &&
    nextTip &&
    prev.tipTime === nextTip.time &&
    prev.tipValue === nextTip.value
  ) {
    return
  }

  if (
    sameHead &&
    nextLen === prev.len &&
    nextTip &&
    prev.tipTime === nextTip.time &&
    prev.tipValue !== nextTip.value
  ) {
    series.update(nextTip)
    stateRef.current = {
      ...prev,
      tipValue: nextTip.value,
      fitted: true,
    }
    return
  }

  if (sameHead && nextLen === prev.len + 1 && nextTip && nextTip.time > prev.tipTime) {
    series.update(nextTip)
    stateRef.current = {
      firstTime: nextFirst.time,
      len: nextLen,
      tipTime: nextTip.time,
      tipValue: nextTip.value,
      fitted: true,
    }
    if (liveScroll) {
      try {
        chart.timeScale().scrollToRealTime()
      } catch {
        /* ignore */
      }
    }
    return
  }

  series.setData(data)
  const shouldFit = forceFit || !prev?.fitted || prev.firstTime !== nextFirst?.time
  if (typeof chart._obQuietZoom === 'function') chart._obQuietZoom(500)
  if (shouldFit && data.length) {
    chart.timeScale().fitContent()
  } else if (liveScroll && data.length) {
    try {
      chart.timeScale().scrollToRealTime()
    } catch {
      /* ignore */
    }
  }

  stateRef.current = {
    firstTime: nextFirst?.time ?? null,
    len: nextLen,
    tipTime: nextTip?.time ?? null,
    tipValue: nextTip?.value ?? null,
    fitted: true,
  }
}
