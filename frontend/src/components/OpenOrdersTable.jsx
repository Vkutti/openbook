import { useState } from 'react'
import { cancelOrder } from '../api/client'
import { fmtInt, fmtPrice } from '../lib/format'

export default function OpenOrdersTable({ orders = [], onChanged, compact = false }) {
  const [busyId, setBusyId] = useState(null)
  const [error, setError] = useState(null)
  const [pendingCancel, setPendingCancel] = useState(() => new Set())

  if (!orders.length && !pendingCancel.size) {
    return (
      <div className={compact ? 'ob-trade-empty' : 'muted'} style={compact ? undefined : { padding: 8, fontSize: 12 }}>
        {error ? <span className="bear">{error}</span> : 'No Working Orders.'}
      </div>
    )
  }

  async function onCancel(order) {
    if (!order.symbol) {
      setError('Symbol required to cancel')
      return
    }
    const id = order.client_order_id || order.id || order.order_id || `cancel-${order.symbol}`
    const key = String(id)
    setBusyId(key)
    setError(null)
    try {
      await cancelOrder(String(id), { symbol: order.symbol })
      setPendingCancel((prev) => new Set(prev).add(key))
      onChanged?.()
    } catch (err) {
      setError(err.message || 'Cancel failed')
    } finally {
      setBusyId(null)
    }
  }

  const visible = orders.filter((o) => {
    const id = String(o.client_order_id || o.id || o.order_id || '')
    return !pendingCancel.has(id)
  })

  return (
    <div style={{ overflow: 'auto' }}>
      {error && (
        <div className="bear" style={{ fontSize: 11, padding: '4px 6px' }}>
          {error}
        </div>
      )}
      {!visible.length ? (
        <div className={compact ? 'ob-trade-empty' : 'muted'} style={compact ? undefined : { padding: 8, fontSize: 12 }}>
          Cancel Queued…
        </div>
      ) : (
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
            {visible.map((o) => {
              const id = String(o.client_order_id || o.id || o.order_id || `${o.symbol}-${o.side}-${o.price}`)
              const rowBusy = busyId === id
              return (
                <tr key={id}>
                  <td className="mono">{o.symbol}</td>
                  <td className={String(o.side).toUpperCase() === 'BUY' ? 'bull' : 'bear'}>{o.side}</td>
                  {!compact && <td className="muted">{o.type || 'LIMIT'}</td>}
                  <td className="num mono">{fmtInt(o.remaining ?? o.quantity)}</td>
                  <td className="num mono">{o.price != null ? fmtPrice(o.price) : '—'}</td>
                  <td className="num">
                    <button
                      type="button"
                      className="ob-account-linkbtn"
                      disabled={rowBusy || !o.symbol}
                      onClick={() => onCancel(o)}
                    >
                      {rowBusy ? '…' : 'Cancel'}
                    </button>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
    </div>
  )
}
