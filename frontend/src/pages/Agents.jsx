import { Link } from 'react-router-dom'
import AgentRadar from '../components/AgentRadar'
import Metric from '../components/ui/Metric'
import Panel from '../components/ui/Panel'
import StatusPill from '../components/ui/StatusPill'
import EmptyState from '../components/ui/EmptyState'
import Skeleton from '../components/ui/Skeleton'
import { useAgents } from '../hooks/useAgents'
import '../styles/agents.css'

const SORTS = [
  { key: 'trades', label: 'Trades' },
  { key: 'volume', label: 'Volume' },
  { key: 'notional', label: 'Notional' },
]

export default function Agents() {
  const ag = useAgents(3000)
  const terminalSymbol = ag.listings[0]?.symbol || 'ABC'
  const updated =
    ag.updatedAt?.toLocaleTimeString('en-US', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    }) || '—'

  return (
    <div className="ob-agents-page">
      <div className="ob-agents-header">
        <div>
          <div className="ob-overview-kicker">Midnight Exchange · strategy flow</div>
          <h1 className="ob-overview-title">Agents</h1>
          <div className="ob-overview-sub">
            Public strategy aggregates from the live CLOB — who is moving the book. No wallets or
            named trader ids.
          </div>
        </div>
        <div className="ob-overview-meta">
          <StatusPill tone={ag.error ? 'offline' : 'live'} pulse={!ag.error}>
            {ag.error ? 'Backend offline' : 'Live strategies'}
          </StatusPill>
          <span className="muted mono" style={{ fontSize: 11 }}>
            Updated {updated}
          </span>
          <Link className="ob-agents-terminal-link" to={`/?symbol=${encodeURIComponent(terminalSymbol)}`}>
            Open Terminal · {terminalSymbol}
          </Link>
        </div>
      </div>

      {ag.error && <div className="ob-banner error">{ag.error}</div>}

      <div className="ob-metrics-strip" aria-label="Strategy metrics">
        <Metric label="Strategy types" value={ag.totals.types} format="int" hint="with fills" />
        <Metric label="Fills" value={ag.totals.trades} format="int" hint="counted sides" />
        <Metric label="Buy fills" value={ag.totals.buys} format="int" />
        <Metric label="Sell fills" value={ag.totals.sells} format="int" />
        <Metric label="Share volume" value={ag.totals.volume} format="int" />
        <Metric label="Notional" value={ag.totals.notional} format="notional" hint="approx" />
      </div>

      <div className="ob-agents-grid">
        <Panel
          className="ob-agents-main"
          title="Ranked strategies"
          action={
            <div className="ob-tf-group" role="group" aria-label="Sort strategies">
              {SORTS.map((s) => (
                <button
                  key={s.key}
                  type="button"
                  className={ag.sortKey === s.key ? 'active' : ''}
                  onClick={() => ag.setSortKey(s.key)}
                >
                  {s.label}
                </button>
              ))}
            </div>
          }
        >
          {ag.loading && !ag.ranked.length ? (
            <Skeleton height={280} />
          ) : !ag.ranked.length ? (
            <EmptyState
              title="Waiting for fills"
              detail="Strategy rankings appear once the live tape records trades."
            />
          ) : (
            <AgentRadar
              strategies={ag.ranked}
              interactive
              sortKey={ag.sortKey}
              terminalSymbol={terminalSymbol}
            />
          )}
        </Panel>

        <Panel
          title="Listings · jump to tape"
          action={
            <div className="ob-tf-group ob-sector-chips" role="group" aria-label="Sector filter">
              {ag.sectors.map((sec) => (
                <button
                  key={sec}
                  type="button"
                  className={ag.sector === sec ? 'active' : ''}
                  onClick={() => ag.setSector(sec)}
                >
                  {sec === 'ALL' ? 'All' : sec}
                </button>
              ))}
            </div>
          }
        >
          {!ag.listings.length ? (
            <EmptyState title="No listings" detail="Profile listings load from /live/listings." />
          ) : (
            <div className="ob-agents-listings">
              {ag.listings.map((l) => (
                <Link
                  key={l.symbol}
                  className="ob-agents-listing-row"
                  to={`/?symbol=${encodeURIComponent(l.symbol)}`}
                >
                  <span className="ticker">{l.symbol}</span>
                  <span className="muted">{l.sector}</span>
                  <span className="muted listing-name">{l.name || l.tagline || ''}</span>
                </Link>
              ))}
            </div>
          )}
          <p className="ob-agents-footnote muted">
            Sector chips filter symbols only — strategy stats stay book-wide (fills have no sector
            field).
          </p>
        </Panel>
      </div>

      <p className="ob-agents-footnote muted" style={{ marginTop: 4 }}>
        Totals recount each trade once per side type present on the fill. Paper trading / custom
        bots ship in a later phase.
      </p>
    </div>
  )
}
