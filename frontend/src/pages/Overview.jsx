import { useState } from 'react'
import { Link } from 'react-router-dom'
import ActivityChart from '../components/overview/ActivityChart'
import Metric from '../components/ui/Metric'
import Panel from '../components/ui/Panel'
import StatusPill from '../components/ui/StatusPill'
import EmptyState from '../components/ui/EmptyState'
import { useOverview } from '../hooks/useOverview'
import { fmtInt, fmtPct, fmtPrice, tickToLabel } from '../lib/format'

function MoverTable({ rows }) {
  if (!rows.length) {
    return <EmptyState title="No movers yet" detail="Prices appear once the live book publishes." />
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
          {rows.slice(0, 8).map((r) => (
            <tr key={r.symbol}>
              <td>
                <Link className="ticker" to={`/terminal?symbol=${r.symbol}`}>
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
          <div className="ob-overview-kicker">Midnight Exchange · public tape</div>
          <div className="ob-overview-sub" style={{ marginTop: 2 }}>
            Equal-weight composite and session stats from the live CLOB — not fabricated demo data.
          </div>
        </div>
        <div className="ob-overview-meta">
          <StatusPill tone={ov.connected ? 'live' : 'offline'} pulse={ov.connected}>
            {ov.connected ? 'Backend connected' : 'Backend offline'}
          </StatusPill>
          <StatusPill tone={ov.session?.is_open ? 'open' : 'closed'}>
            {ov.session?.is_open
              ? `Session open · ${String(ov.session.phase || '').replaceAll('_', ' ')}`
              : 'Session closed'}
          </StatusPill>
          <span className="muted mono" style={{ fontSize: 11 }}>
            Updated {updated}
          </span>
        </div>
      </div>

      {ov.error && <div className="ob-banner error">{ov.error}</div>}

      <div className="ob-metrics-strip" aria-label="Exchange metrics">
        <Metric label="Traded volume" value={ov.metrics.totalVolume} format="int" hint="shares" />
        <Metric
          label="Participants"
          value={ov.metrics.participants}
          format="int"
          hint="agent accounts"
        />
        <Metric label="Strategies" value={ov.metrics.agents} format="int" hint="active types" />
        <Metric label="Executions" value={ov.metrics.trades} format="int" hint="fills" />
        <Metric
          label="Instruments"
          value={ov.metrics.activeInstruments}
          format="int"
          hint={`of ${ov.metrics.instruments} listed`}
        />
      </div>

      <div className="ob-overview-grid">
        <Panel
          className="ob-overview-chart"
          title="Market activity · equal-weight composite mid"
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

        <div className="ob-overview-movers">
          <Panel
            title="Market movers"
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

          <Panel title="Exchange health">
            <div className="ob-health-grid">
              <div>
                <div className="ob-health-label">Connectivity</div>
                <div>{ov.connected ? 'Connected' : 'Offline'}</div>
              </div>
              <div>
                <div className="ob-health-label">Session mode</div>
                <div className="mono">{ov.session?.session_mode || '—'}</div>
              </div>
              <div>
                <div className="ob-health-label">Sim tick</div>
                <div className="mono">
                  {worker.current_tick ?? ov.snapshot?.tick ?? '—'}
                </div>
              </div>
              <div>
                <div className="ob-health-label">Trading date</div>
                <div className="mono">{worker.trading_date || ov.live?.day?.run_id || '—'}</div>
              </div>
              <div>
                <div className="ob-health-label">WS clients</div>
                <div className="mono">
                  {ov.health?.ws_clients ?? '—'} / {ov.health?.ws_limit ?? '—'}
                </div>
              </div>
              <div>
                <div className="ob-health-label">Worker</div>
                <div>{worker.running ? 'Running' : 'Stopped'}</div>
              </div>
            </div>
          </Panel>
        </div>

        <div className="ob-overview-bottom">
          <Panel title="Recent executions">
            {!ov.executions.length ? (
              <EmptyState title="No recent fills" detail="Tape populates as agents trade." />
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
                    {ov.executions.slice(0, 14).map((ex) => (
                      <tr key={ex.id}>
                        <td className="ticker">{ex.symbol}</td>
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

          <Panel title="Live activity">
            {!ov.activity.length ? (
              <EmptyState title="Quiet tape" detail="Headlines and fills will appear here." />
            ) : (
              <ul className="ob-feed-list">
                {ov.activity.map((ev) => (
                  <li key={ev.id} className="ob-feed-item">
                    <div className={`ob-feed-type is-${ev.type}`}>{ev.type}</div>
                    <div>
                      <div className="ob-feed-label">{ev.label}</div>
                      {ev.meta ? <div className="ob-feed-meta">{ev.meta}</div> : null}
                    </div>
                    <div className="mono muted">{tickToLabel(ev.tick)}</div>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      </div>
    </div>
  )
}
