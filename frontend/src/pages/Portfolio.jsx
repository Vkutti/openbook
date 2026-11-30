import { Link } from 'react-router-dom'
import EquityCurveChart from '../components/EquityCurveChart'
import Metric from '../components/ui/Metric'
import Panel from '../components/ui/Panel'
import StatusPill from '../components/ui/StatusPill'
import EmptyState from '../components/ui/EmptyState'
import Skeleton from '../components/ui/Skeleton'
import { usePortfolio } from '../hooks/usePortfolio'
import { fmtInt, fmtNotional, fmtPct, fmtPrice, shortStrategy } from '../lib/format'

import '../styles/portfolio.css'

export default function Portfolio() {
  const pf = usePortfolio(3000)
  const eq = pf.equity
  const updated =
    pf.updatedAt?.toLocaleTimeString('en-US', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    }) || '—'

  const pnlClass =
    eq.day_pnl == null ? 'muted' : eq.day_pnl >= 0 ? 'bull' : 'bear'

  return (
    <div className="ob-portfolio-page">
      <div className="ob-portfolio-header">
        <div>
          <div className="ob-overview-kicker">Midnight Exchange · simulated desk</div>
          <h1 className="ob-overview-title">Portfolio</h1>
          <div className="ob-overview-sub">
            {pf.data?.label || 'Aggregate mark-to-market across all agents — not a user account.'}
          </div>
        </div>
        <div className="ob-overview-meta">
          <StatusPill tone={pf.error ? 'offline' : 'live'} pulse={!pf.error}>
            {pf.error ? 'Backend offline' : `Source · ${pf.data?.source || '—'}`}
          </StatusPill>
          {pf.data?.trading_date && (
            <StatusPill tone="open">{pf.data.trading_date}</StatusPill>
          )}
          <span className="muted mono" style={{ fontSize: 11 }}>
            Updated {updated}
          </span>
        </div>
      </div>

      {pf.error && <div className="ob-banner error">{pf.error}</div>}

      <div className="ob-metrics-strip" aria-label="Desk equity">
        <Metric label="Desk MTM" value={eq.mtm} format="notional" hint="all agents" />
        <Metric label="Cash" value={eq.cash} format="notional" />
        <Metric label="Securities" value={eq.securities_value} format="notional" />
        <Metric label="Day open" value={eq.day_open_mtm} format="notional" />
        <div className="ob-metric">
          <div className="ob-metric-label">Day P&amp;L</div>
          <div className={`ob-metric-value mono ${pnlClass}`}>
            {eq.day_pnl == null
              ? '—'
              : `${eq.day_pnl >= 0 ? '+' : ''}${fmtNotional(eq.day_pnl)}`}
          </div>
          <div className="ob-metric-foot">
            <span className={`mono ${pnlClass}`}>{fmtPct((eq.day_return_pct || 0) / 100)}</span>
          </div>
        </div>
      </div>

      <div className="ob-portfolio-grid">
        <Panel className="ob-portfolio-chart" title="Equity curve · closed days">
          <EquityCurveChart points={pf.curve} loading={pf.loading} />
        </Panel>

        <Panel title="Sector allocation">
          {!pf.sectors.length ? (
            <EmptyState
              title="No sector weights yet"
              detail="Weights appear once the worker publishes holdings with market values."
            />
          ) : (
            <div className="ob-sector-bars">
              {pf.sectors.map((s) => (
                <div className="ob-sector-row" key={s.sector}>
                  <div className="ob-sector-meta">
                    <span>{s.sector}</span>
                    <span className="mono muted">{fmtPct(s.weight)}</span>
                  </div>
                  <div className="ob-sector-track">
                    <div
                      className="ob-sector-fill"
                      style={{ width: `${Math.min(100, (s.weight || 0) * 100)}%` }}
                    />
                  </div>
                  <div className="mono muted" style={{ fontSize: 11 }}>
                    {fmtNotional(s.market_value)}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>

      <div className="ob-portfolio-grid">
        <Panel title="Holdings by symbol">
          {pf.loading && !pf.holdings.length ? (
            <Skeleton height={200} />
          ) : !pf.holdings.length ? (
            <EmptyState title="No holdings" detail="Waiting for portfolio snapshot from the live worker." />
          ) : (
            <div style={{ overflow: 'auto' }}>
              <table className="ob-table">
                <thead>
                  <tr>
                    <th>Symbol</th>
                    <th>Sector</th>
                    <th className="num">Shares</th>
                    <th className="num">Mark</th>
                    <th className="num">Value</th>
                    <th className="num">Wt</th>
                  </tr>
                </thead>
                <tbody>
                  {pf.holdings.map((h) => (
                    <tr key={h.symbol}>
                      <td>
                        <Link className="ticker" to={`/?symbol=${encodeURIComponent(h.symbol)}`}>
                          {h.symbol}
                        </Link>
                      </td>
                      <td className="muted">{h.sector || '—'}</td>
                      <td className="num mono">{h.shares == null ? '—' : fmtInt(h.shares)}</td>
                      <td className="num mono">{fmtPrice(h.mark)}</td>
                      <td className="num mono">
                        {h.market_value == null ? '—' : fmtNotional(h.market_value)}
                      </td>
                      <td className="num mono muted">
                        {h.weight == null ? '—' : fmtPct(h.weight)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        <Panel title="Strategy day P&amp;L">
          {!pf.strategies.length ? (
            <EmptyState
              title="No strategy equity"
              detail="Intraday strategy MTM publishes with portfolio snapshots; EOD rows come from day_summary."
            />
          ) : (
            <div style={{ overflow: 'auto' }}>
              <table className="ob-table">
                <thead>
                  <tr>
                    <th>Strategy</th>
                    <th className="num">Agents</th>
                    <th className="num">MTM</th>
                    <th className="num">Day P&amp;L</th>
                    <th className="num">Ret</th>
                  </tr>
                </thead>
                <tbody>
                  {pf.strategies.map((s) => (
                    <tr key={s.type}>
                      <td>{shortStrategy(s.type)}</td>
                      <td className="num mono muted">{fmtInt(s.n_agents)}</td>
                      <td className="num mono">{fmtNotional(s.mtm)}</td>
                      <td
                        className={`num mono ${s.day_pnl >= 0 ? 'bull' : 'bear'}`}
                      >
                        {s.day_pnl >= 0 ? '+' : ''}
                        {fmtNotional(s.day_pnl)}
                      </td>
                      <td className={`num mono ${s.return_pct >= 0 ? 'bull' : 'bear'}`}>
                        {fmtPct((s.return_pct || 0) / 100)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>

      <p className="ob-portfolio-footnote muted">
        Paper trading and personal wallets ship in Phase 4. This page is the whole-agent desk view
        only.
      </p>
    </div>
  )
}
