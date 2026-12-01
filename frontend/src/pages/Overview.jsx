import { useState } from 'react'
import { Link } from 'react-router-dom'
import ActivityChart from '../components/overview/ActivityChart'
import ChartCarousel from '../components/overview/ChartCarousel'
import MarketNewsPanel from '../components/overview/MarketNewsPanel'
import PriceTicker from '../components/overview/PriceTicker'
import Metric from '../components/ui/Metric'
import Panel from '../components/ui/Panel'
import StatusPill from '../components/ui/StatusPill'
import EmptyState from '../components/ui/EmptyState'
import { useOverview } from '../hooks/useOverview'
import { fmtInt, fmtPct, fmtPrice, tickToLabel } from '../lib/format'

function MoverTable({ rows }) {
  if (!rows.length) {
    return <EmptyState title="No Movers Yet" detail="Prices appear once the live book publishes." />
  }
  return (
    <div style={{ overflow: 'auto' }}>
      <table className="ob-table">
        <thead>
          <tr>
            <th>Symbol</th>
            <th className="num">Last</th>
            <th className="num">Chg</th>
            <th className="num">%</th>
            <th className="num">Vol</th>
          </tr>
        </thead>
        <tbody>
          {rows.slice(0, 24).map((r) => (
            <tr key={r.symbol}>
              <td>
                <Link className="ticker" to={`/?symbol=${r.symbol}`}>
                  {r.symbol}
                </Link>
              </td>
              <td className="num mono">{fmtPrice(r.price)}</td>
              <td className={`num mono ${r.abs == null ? 'muted' : r.abs >= 0 ? 'bull' : 'bear'}`}>
                {r.abs == null ? '—' : `${r.abs >= 0 ? '+' : ''}${r.abs.toFixed(2)}`}
              </td>
              <td className={`num mono ${r.change == null ? 'muted' : r.change >= 0 ? 'bull' : 'bear'}`}>
                {fmtPct(r.change)}
              </td>
              <td className="num mono">{fmtInt(r.volume)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function Overview() {
  const ov = useOverview(2500)
  const [moverTab, setMoverTab] = useState('active')

  const moverRows =
    moverTab === 'gainers'
      ? ov.movers.gainers
      : moverTab === 'decliners'
        ? ov.movers.decliners
        : ov.movers.mostActive

  const worker = ov.live?.worker || ov.health?.live_worker || {}
  const updated =
    ov.updatedAt?.toLocaleTimeString('en-US', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    }) || '—'

  return (
    <div className="ob-overview">
      <div className="ob-overview-header">
        <div>
          <h1 className="ob-overview-title">Overview</h1>
          <p className="ob-overview-sub">
            Live tape, featured charts, and market-moving headlines.
          </p>
        </div>
        <div className="ob-overview-meta">
          <StatusPill tone={ov.connected ? 'live' : 'offline'} pulse={ov.connected}>
            {ov.connected ? 'Backend Connected' : 'Backend Offline'}
          </StatusPill>
          <StatusPill tone={ov.session?.is_open ? 'open' : 'closed'}>
            {ov.session?.is_open
              ? `Session Open · ${String(ov.session.phase || '').replaceAll('_', ' ')}`
              : 'Session Closed'}
          </StatusPill>
          <span className="muted mono" style={{ fontSize: 11 }}>
            Updated {updated}
          </span>
        </div>
      </div>

      {ov.error && <div className="ob-banner error">{ov.error}</div>}

      <PriceTicker rows={ov.tickerRows} />

      <div className="ob-metrics-strip" aria-label="Exchange metrics">
        <Metric label="Traded Volume" value={ov.metrics.totalVolume} format="int" hint="Shares" />
        <Metric
          label="Participants"
          value={ov.metrics.participants}
          format="int"
          hint="Agent Accounts"
        />
        <Metric label="Strategies" value={ov.metrics.agents} format="int" hint="Active Types" />
        <Metric label="Executions" value={ov.metrics.trades} format="int" hint="Fills" />
        <Metric
          label="Instruments"
          value={ov.metrics.activeInstruments}
          format="int"
          hint={`Of ${ov.metrics.instruments} Listed`}
        />
      </div>

      <div className="ob-overview-finance">
        <div className="ob-overview-main">
          <Panel className="ob-overview-carousel-panel" bodyClassName="ob-carousel-body" title="Featured">
            <ChartCarousel
              slides={ov.featuredSlides}
              seriesBySymbol={ov.seriesBySymbol}
              loading={ov.loading}
            />
          </Panel>

          <div className="ob-overview-mid">
            <Panel
              className="ob-overview-chart"
              title="Market · Equal-Weight Composite"
              action={
                <div className="ob-tf-group" role="group" aria-label="Chart timeframe">
                  {ov.timeframes.map((tf) => (
                    <button
                      key={tf}
                      type="button"
                      className={`ob-tf-btn${ov.timeframe === tf ? ' active' : ''}`}
                      onClick={() => ov.setTimeframe(tf)}
                    >
                      {tf}
                    </button>
                  ))}
                </div>
              }
              bodyClassName="ob-chart-body"
            >
              <ActivityChart
                points={ov.compositeSeries}
                loading={ov.loading}
                error={ov.error}
              />
            </Panel>

            <Panel
              title="Market Movers"
              action={
                <div className="ob-mover-tabs" role="tablist">
                  {[
                    ['active', 'Active'],
                    ['gainers', 'Gainers'],
                    ['decliners', 'Decliners'],
                  ].map(([id, label]) => (
                    <button
                      key={id}
                      type="button"
                      role="tab"
                      aria-selected={moverTab === id}
                      className={`ob-mover-tab${moverTab === id ? ' active' : ''}`}
                      onClick={() => setMoverTab(id)}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              }
            >
              <MoverTable rows={moverRows} />
            </Panel>
          </div>

          <Panel title="Recent Executions">
            {!ov.executions.length ? (
              <EmptyState title="No Recent Fills" detail="Tape populates as agents trade." />
            ) : (
              <div style={{ overflow: 'auto' }}>
                <table className="ob-table">
                  <thead>
                    <tr>
                      <th>Sym</th>
                      <th className="num">Px</th>
                      <th className="num">Qty</th>
                      <th>Route</th>
                      <th className="num">Tick</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ov.executions.slice(0, 12).map((ex) => (
                      <tr key={ex.id}>
                        <td>
                          <Link className="ticker" to={`/?symbol=${ex.symbol}`}>
                            {ex.symbol}
                          </Link>
                        </td>
                        <td className="num mono">{fmtPrice(ex.price)}</td>
                        <td className="num mono">{fmtInt(ex.quantity)}</td>
                        <td className="muted" style={{ fontSize: 11 }}>
                          {[ex.buyType, ex.sellType].filter(Boolean).join(' → ') || '—'}
                        </td>
                        <td className="num mono muted">{tickToLabel(ex.tick)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </div>

        <aside className="ob-overview-side">
          <Panel
            title="News & Events"
            action={
              <span className="muted mono" style={{ fontSize: 11 }}>
                {worker.trading_date || 'live'}
              </span>
            }
            bodyClassName="ob-news-body"
          >
            <MarketNewsPanel
              headlines={ov.headlines}
              economy={ov.economy}
              filter={ov.newsFilter}
              onFilterChange={ov.setNewsFilter}
            />
          </Panel>
        </aside>
      </div>
    </div>
  )
}
