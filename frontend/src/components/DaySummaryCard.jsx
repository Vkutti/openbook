import { fmtPct, fmtPrice, shortStrategy } from '../lib/format'

export default function DaySummaryCard({ summary, symbol }) {
  if (!summary || summary.available === false) {
    return (
      <div className="empty muted">
        No closed-session summary yet — day still in progress or unfinished.
      </div>
    )
  }

  const sym = summary.symbols?.[symbol] || null
  const strategies = summary.strategies || []

  return (
    <div className="day-summary">
      <div className="day-summary-grid mono">
        <div>
          <div className="muted label">Open</div>
          <div>{fmtPrice(sym?.open)}</div>
        </div>
        <div>
          <div className="muted label">High</div>
          <div>{fmtPrice(sym?.high)}</div>
        </div>
        <div>
          <div className="muted label">Low</div>
          <div>{fmtPrice(sym?.low)}</div>
        </div>
        <div>
          <div className="muted label">Close</div>
          <div>{fmtPrice(sym?.close)}</div>
        </div>
        <div>
          <div className="muted label">VWAP</div>
          <div>{fmtPrice(sym?.vwap)}</div>
        </div>
        <div>
          <div className="muted label">Volume</div>
          <div>{sym?.volume ?? '—'}</div>
        </div>
      </div>

      {strategies.length > 0 && (
        <div className="day-summary-strats">
          <div className="muted label" style={{ marginBottom: 6 }}>
            Strategy P&amp;L (public aggregates)
          </div>
          {strategies.slice(0, 6).map((s) => (
            <div className="day-summary-row" key={s.type}>
              <span>{shortStrategy(s.type)}</span>
              <span className={s.pnl >= 0 ? 'bull' : 'bear'}>
                {s.pnl >= 0 ? '+' : ''}
                {Number(s.pnl).toFixed(0)}
              </span>
              <span className="muted">{fmtPct((s.return_pct || 0) / 100)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
