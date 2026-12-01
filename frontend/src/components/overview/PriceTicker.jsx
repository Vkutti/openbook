import { Link } from 'react-router-dom'
import { fmtPct, fmtPrice } from '../../lib/format'

export default function PriceTicker({ rows = [] }) {
  if (!rows.length) {
    return (
      <div className="ob-ticker" aria-label="Market prices">
        <div className="ob-ticker-empty muted">Waiting for live quotes…</div>
      </div>
    )
  }

  // Duplicate the strip so CSS marquee can loop seamlessly.
  const loop = [...rows, ...rows]

  return (
    <div className="ob-ticker" aria-label="Live market prices">
      <div className="ob-ticker-track">
        {loop.map((row, i) => {
          const tone =
            row.change == null ? 'flat' : row.change > 0 ? 'up' : row.change < 0 ? 'down' : 'flat'
          return (
            <Link
              key={`${row.symbol}-${i}`}
              className={`ob-ticker-item is-${tone}`}
              to={`/?symbol=${row.symbol}`}
            >
              <span className="ob-ticker-sym">{row.symbol}</span>
              <span className="ob-ticker-px mono">{fmtPrice(row.price)}</span>
              <span className={`ob-ticker-chg mono ${tone === 'up' ? 'bull' : tone === 'down' ? 'bear' : 'muted'}`}>
                {fmtPct(row.change)}
              </span>
            </Link>
          )
        })}
      </div>
    </div>
  )
}
