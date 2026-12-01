import { useMemo, useState } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import EquityCurveChart from '../components/EquityCurveChart'
import OpenOrdersTable from '../components/OpenOrdersTable'
import Metric from '../components/ui/Metric'
import Panel from '../components/ui/Panel'
import StatusPill from '../components/ui/StatusPill'
import EmptyState from '../components/ui/EmptyState'
import Skeleton from '../components/ui/Skeleton'
import { useAuth } from '../auth/AuthProvider'
import { useMyPortfolio } from '../hooks/useMyPortfolio'
import { usePortfolio } from '../hooks/usePortfolio'
import { fmtInt, fmtNotional, fmtPct, fmtPrice, shortStrategy, tickToLabel } from '../lib/format'

import '../styles/portfolio.css'

function DeskPortfolio() {
  const pf = usePortfolio(3000)
  const eq = pf.equity
  const updated =
    pf.updatedAt?.toLocaleTimeString('en-US', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    }) || '—'

  const pnlClass = eq.day_pnl == null ? 'muted' : eq.day_pnl >= 0 ? 'bull' : 'bear'

  return (
    <div className="ob-desk-view">
      <div className="ob-desk-toolbar">
        <StatusPill tone={pf.error ? 'offline' : 'live'} pulse={!pf.error}>
          {pf.error ? 'Backend Offline' : `Source · ${pf.data?.source || '—'}`}
        </StatusPill>
        {pf.data?.trading_date && <StatusPill tone="open">{pf.data.trading_date}</StatusPill>}
        <span className="muted mono" style={{ fontSize: 11 }}>
          Updated {updated}
        </span>
      </div>

      {pf.error && <div className="ob-banner error">{pf.error}</div>}

      <div className="ob-desk-metrics" aria-label="Desk Equity">
        <Metric label="Desk MTM" value={eq.mtm} format="notional" hint="All Agents" />
        <Metric label="Cash" value={eq.cash} format="notional" />
        <Metric label="Securities" value={eq.securities_value} format="notional" />
        <Metric label="Day Open" value={eq.day_open_mtm} format="notional" />
        <div className="ob-metric">
          <div className="ob-metric-label">Day P&amp;L</div>
          <div className={`ob-metric-value mono ${pnlClass}`}>
            {eq.day_pnl == null
              ? '—'
              : `${eq.day_pnl >= 0 ? '+' : ''}${fmtNotional(eq.day_pnl)}`}
          </div>
          <div className="ob-metric-foot">
            {eq.day_return_pct == null ? (
              <span className="muted">—</span>
            ) : (
              <span className={`mono ${pnlClass}`}>{fmtPct(eq.day_return_pct / 100)}</span>
            )}
          </div>
        </div>
      </div>

      <div className="ob-portfolio-grid">
        <Panel className="ob-portfolio-chart" title="Equity Curve">
          <EquityCurveChart points={pf.curve} loading={pf.loading} />
        </Panel>

        <Panel title="Sector Allocation">
          {!pf.sectors.length ? (
            <EmptyState
              title="No Sector Weights"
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
        <Panel title="Holdings">
          {pf.loading && !pf.holdings.length ? (
            <Skeleton height={200} />
          ) : !pf.holdings.length ? (
            <EmptyState title="No Holdings" detail="Waiting for a portfolio snapshot from the live worker." />
          ) : (
            <div className="ob-desk-table-wrap">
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

        <Panel title="Strategy Day P&L">
          {!pf.strategies.length ? (
            <EmptyState
              title="No Strategy Equity"
              detail="Intraday strategy MTM publishes with portfolio snapshots."
            />
          ) : (
            <div className="ob-desk-table-wrap">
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
                      <td className={`num mono ${s.day_pnl >= 0 ? 'bull' : 'bear'}`}>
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
    </div>
  )
}

function MyPaperPortfolio() {
  const outlet = useOutletContext() || {}
  const mine = useMyPortfolio(3000)
  const recentFills = useMemo(() => [...(mine.fills || [])].reverse().slice(0, 40), [mine.fills])

  if (!mine.user) {
    return (
      <EmptyState
        title="Sign In for Your Paper Wallet"
        detail="Use Account to register, then Trade to invest against the live book."
      />
    )
  }

  if (mine.error) {
    return <div className="ob-banner error">{mine.error}</div>
  }

  return (
    <div className="ob-desk-view">
      <div className="ob-desk-toolbar">
        <StatusPill tone="live" pulse>
          Paper Wallet
        </StatusPill>
        <Link to="/trade" className="ob-account-linkbtn">
          Open Trade →
        </Link>
        {!mine.user && (
          <button type="button" className="ob-account-linkbtn" onClick={() => outlet.openAccount?.()}>
            Sign In
          </button>
        )}
      </div>

      <div className="ob-desk-metrics is-paper" aria-label="Paper Equity">
        <Metric label="MTM" value={mine.equity.mtm} format="notional" />
        <Metric label="Cash" value={mine.equity.cash} format="notional" />
        <Metric
          label="Buying Power"
          value={mine.equity.buying_power ?? mine.equity.cash}
          format="notional"
        />
        <Metric label="Securities" value={mine.equity.securities_value} format="notional" />
      </div>

      <div className="ob-portfolio-grid">
        <Panel title="Holdings">
          {mine.loading && !mine.holdings.length ? (
            <Skeleton height={160} />
          ) : !mine.holdings.length ? (
            <EmptyState title="No Holdings Yet" detail="Place buys on the Trade tab to build a book." />
          ) : (
            <div className="ob-desk-table-wrap">
              <table className="ob-table">
                <thead>
                  <tr>
                    <th>Symbol</th>
                    <th className="num">Shares</th>
                    <th className="num">Mark</th>
                    <th className="num">Value</th>
                  </tr>
                </thead>
                <tbody>
                  {mine.holdings.map((h) => (
                    <tr key={h.symbol}>
                      <td>
                        <Link className="ticker" to={`/trade?symbol=${encodeURIComponent(h.symbol)}`}>
                          {h.symbol}
                        </Link>
                      </td>
                      <td className="num mono">{fmtInt(h.shares)}</td>
                      <td className="num mono">{fmtPrice(h.mark)}</td>
                      <td className="num mono">{fmtNotional(h.market_value)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        <Panel title="Working Orders">
          <OpenOrdersTable orders={mine.openOrders} onChanged={() => mine.refresh()} />
        </Panel>
      </div>

      <Panel title="Recent Fills">
        {!recentFills.length ? (
          <EmptyState title="No Fills Yet" detail="Executions from the live CLOB show up here." />
        ) : (
          <div className="ob-desk-table-wrap">
            <table className="ob-table">
              <thead>
                <tr>
                  <th>Tick</th>
                  <th>Symbol</th>
                  <th>Side</th>
                  <th className="num">Qty</th>
                  <th className="num">Price</th>
                </tr>
              </thead>
              <tbody>
                {recentFills.map((f, i) => (
                  <tr key={`${f.order_id || 'f'}-${i}`}>
                    <td className="mono muted">{f.tick != null ? tickToLabel(f.tick) : '—'}</td>
                    <td className="mono">{f.symbol}</td>
                    <td className={String(f.side).toUpperCase() === 'BUY' ? 'bull' : 'bear'}>{f.side}</td>
                    <td className="num mono">{fmtInt(f.quantity)}</td>
                    <td className="num mono">{fmtPrice(f.price)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  )
}

export default function Portfolio() {
  const { user } = useAuth()
  const [tab, setTab] = useState(user ? 'mine' : 'desk')

  return (
    <div className="ob-portfolio-page">
      <div className="ob-portfolio-header">
        <h1 className="ob-overview-title">Portfolio</h1>
        <div className="ob-tf-group" role="group" aria-label="Portfolio View">
          <button type="button" className={tab === 'mine' ? 'active' : ''} onClick={() => setTab('mine')}>
            My Paper
          </button>
          <button type="button" className={tab === 'desk' ? 'active' : ''} onClick={() => setTab('desk')}>
            Desk
          </button>
        </div>
      </div>

      {tab === 'mine' ? <MyPaperPortfolio /> : <DeskPortfolio />}
    </div>
  )
}
