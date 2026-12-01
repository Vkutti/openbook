import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import PriceChart from '../PriceChart'
import EmptyState from '../ui/EmptyState'
import Skeleton from '../ui/Skeleton'
import { fmtPct, fmtPrice } from '../../lib/format'

export default function ChartCarousel({
  slides = [],
  seriesBySymbol = {},
  loading = false,
  intervalMs = 7000,
}) {
  const [idx, setIdx] = useState(0)
  const count = slides.length
  const safeIdx = count ? idx % count : 0
  const active = count ? slides[safeIdx] : null

  useEffect(() => {
    if (count <= 1) return undefined
    const id = setInterval(() => setIdx((v) => (v + 1) % count), intervalMs)
    return () => clearInterval(id)
  }, [count, intervalMs])

  const slideKey = slides.map((s) => s.symbol).join(',')
  useEffect(() => {
    setIdx(0)
  }, [slideKey])

  const series = useMemo(() => {
    if (!active) return null
    return seriesBySymbol[active.symbol] || {
      symbol: active.symbol,
      points: [],
      auctions: [],
      halts: [],
    }
  }, [active, seriesBySymbol])

  if (!count) {
    return (
      <div className="ob-carousel">
        <EmptyState title="No Charts Yet" detail="Featured names appear once books publish." />
      </div>
    )
  }

  const tone =
    active.change == null ? '' : active.change >= 0 ? 'bull' : 'bear'

  return (
    <div className="ob-carousel">
      <div className="ob-carousel-header">
        <div className="ob-carousel-identity">
          <Link className="ob-carousel-sym" to={`/?symbol=${active.symbol}`}>
            {active.symbol}
          </Link>
          {active.sector ? <span className="ob-carousel-sector muted">{active.sector}</span> : null}
          <div className="ob-carousel-px">
            <span className="mono">{fmtPrice(active.price)}</span>
            <span className={`mono ${tone}`}>{fmtPct(active.change)}</span>
          </div>
        </div>
        <div className="ob-carousel-dots" role="tablist" aria-label="Featured charts">
          {slides.map((slide, i) => (
            <button
              key={slide.symbol}
              type="button"
              role="tab"
              aria-selected={i === safeIdx}
              className={`ob-carousel-dot${i === safeIdx ? ' active' : ''}`}
              onClick={() => setIdx(i)}
              title={slide.symbol}
            />
          ))}
        </div>
      </div>

      <div className="ob-carousel-chart">
        {loading && !(series?.points?.length) ? (
          <Skeleton height={220} />
        ) : (
          <PriceChart
            series={series}
            tick={series?.points?.at?.(-1)?.tick}
            auctions={series?.auctions || []}
            halts={series?.halts || []}
          />
        )}
      </div>

      <div className="ob-carousel-rail" aria-label="Featured symbols">
        {slides.map((slide, i) => (
          <button
            key={slide.symbol}
            type="button"
            className={`ob-carousel-chip${i === safeIdx ? ' active' : ''}`}
            onClick={() => setIdx(i)}
          >
            <span className="ob-carousel-chip-sym">{slide.symbol}</span>
            <span
              className={`mono ${
                slide.change == null ? 'muted' : slide.change >= 0 ? 'bull' : 'bear'
              }`}
            >
              {fmtPct(slide.change)}
            </span>
          </button>
        ))}
      </div>
    </div>
  )
}
