import { fmtInt, fmtNotional, shortStrategy } from '../lib/format'

export default function AgentRadar({ strategies = [] }) {
  const maxTrades = Math.max(1, ...strategies.map((s) => s.trades || 0))

  return (
    <div className="agents">
      <div className="agents-head mono">
        <span>Strategy</span>
        <span>Trades</span>
        <span>Vol</span>
        <span>Notional</span>
      </div>
      <div className="agents-body">
        {strategies.length === 0 && <div className="empty muted">No fills yet</div>}
        {strategies.map((s) => (
          <div className="agent-row" key={s.type}>
            <div className="agent-bar" style={{ width: `${(s.trades / maxTrades) * 100}%` }} />
            <span className="name">{shortStrategy(s.type)}</span>
            <span className="mono">{fmtInt(s.trades)}</span>
            <span className="mono muted">{fmtInt(s.volume)}</span>
            <span className="mono muted">{fmtNotional(s.notional)}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
