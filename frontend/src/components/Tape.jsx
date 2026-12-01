import { fmtInt, fmtPrice, shortStrategy, tickToLabel } from '../lib/format'

export default function Tape({ tape = [], symbol }) {
  const rows = [...tape].reverse().filter((t) => !symbol || t.symbol === symbol)

  return (
    <div className="tape">
      <div className="tape-head mono">
        <span>Time</span>
        <span>Px</span>
        <span>Qty</span>
        <span>Buy</span>
        <span>Sell</span>
      </div>
      <div className="tape-body">
        {rows.length === 0 && <div className="empty muted">No Prints Yet</div>}
        {rows.map((t, i) => (
          <div className="tape-row mono" key={`${t.tick}-${t.price}-${i}`}>
            <span className="muted">{tickToLabel(t.tick)}</span>
            <span className={t.buy_type ? 'bull' : ''}>{fmtPrice(t.price)}</span>
            <span>{fmtInt(t.quantity)}</span>
            <span className="muted">{shortStrategy(t.buy_type)}</span>
            <span className="muted">{shortStrategy(t.sell_type)}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
