import { Link } from 'react-router-dom'
import { fmtInt, fmtNotional, fmtPct, shortStrategy } from '../lib/format'

/**
 * Strategy-level radar: public aggregates only (type / trades / buy-sell / volume).
 * Optional `interactive` rows deep-link to the Terminal for a chosen symbol.
 */
export default function AgentRadar({
  strategies = [],
  interactive = false,
  sortKey = 'trades',
  terminalSymbol = 'ABC',
  compact = false,
}) {
  const maxMetric = Math.max(
    1,
    ...strategies.map((s) => Number(s[sortKey] ?? s.trades ?? 0)),
  )
  const href = `/?symbol=${encodeURIComponent(terminalSymbol || 'ABC')}`

  if (!strategies.length) {
    return <div className="empty muted">No fills yet</div>
  }

  return (
    <div className={`agents ${compact ? 'agents-compact' : ''}`.trim()}>
      <div className={`agents-head mono ${interactive ? 'agents-head-full' : ''}`.trim()}>
        {interactive && <span>#</span>}
        <span>Strategy</span>
        <span>Trades</span>
        {interactive && <span>B/S</span>}
        <span>Vol</span>
        <span>Notional</span>
        {interactive && <span>Share</span>}
      </div>
      <div className="agents-body">
        {strategies.map((s) => {
          const metric = Number(s[sortKey] ?? s.trades ?? 0)
          const buyShare = s.buyShare ?? (s.trades ? Number(s.buys || 0) / s.trades : 0)
          const rowInner = (
            <>
              <div className="agent-bar" style={{ width: `${(metric / maxMetric) * 100}%` }} />
              {interactive && <span className="rank mono muted">{s.rank ?? '—'}</span>}
              <span className="name">{shortStrategy(s.type)}</span>
              <span className="mono">{fmtInt(s.trades)}</span>
              {interactive && (
                <span className="mix" title={`${fmtPct(buyShare)} of fills on the buy side`}>
                  <span className="mix-track">
                    <span className="mix-buy" style={{ width: `${Math.max(0, Math.min(1, buyShare)) * 100}%` }} />
                  </span>
                </span>
              )}
              <span className="mono muted">{fmtInt(s.volume)}</span>
              <span className="mono muted">{fmtNotional(s.notional)}</span>
              {interactive && (
                <span className="mono muted">{fmtPct(s.volumeShare)}</span>
              )}
            </>
          )

          if (!interactive) {
            return (
              <div className="agent-row" key={s.type}>
                {rowInner}
              </div>
            )
          }

          return (
            <Link
              key={s.type}
              className="agent-row agent-row-link"
              to={href}
              title={`Open Terminal · ${terminalSymbol}`}
            >
              {rowInner}
            </Link>
          )
        })}
      </div>
    </div>
  )
}
