import { cancelOrder } from '../api/client'
import { fmtInt, fmtPrice } from '../lib/format'

export default function OpenOrdersTable({ orders = [], onChanged, compact = false }) {
  if (!orders.length) {
    return (
      <div className={compact ? 'ob-trade-empty' : 'muted'} style={compact ? undefined : { padding: 8, fontSize: 12 }}>
        No Working Orders.
      </div>
    )
  }

  async function onCancel(order) {
    if (!order.symbol) return
    // Path id is only a reference; API mints a fresh inbound UUID for cancel.
    const id = order.client_order_id || order.id || order.order_id || `cancel-${order.symbol}`
    try {
      await cancelOrder(String(id), { symbol: order.symbol })
      onChanged?.()
    } catch (err) {
      console.error('cancel failed', err)
    }
  }

  return (
    <div style={{ overflow: 'auto' }}>
      <table className="ob-table">
        <thead>
          <tr>
            <th>Sym</th>
            <th>Side</th>
            {!compact && <th>Type</th>}
            <th className="num">Qty</th>
            <th className="num">Px</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {orders.map((o) => (
            <tr key={o.id || o.order_id || `${o.symbol}-${o.side}-${o.price}`}>
              <td className="mono">{o.symbol}</td>
              <td className={String(o.side).toUpperCase() === 'BUY' ? 'bull' : 'bear'}>{o.side}</td>
              {!compact && <td className="muted">{o.type || 'LIMIT'}</td>}
              <td className="num mono">{fmtInt(o.remaining ?? o.quantity)}</td>
              <td className="num mono">{fmtPrice(o.price)}</td>
              <td className="num">
                <button type="button" className="ob-account-linkbtn" onClick={() => onCancel(o)}>
                  Cancel
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
