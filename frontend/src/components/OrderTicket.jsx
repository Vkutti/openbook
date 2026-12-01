import { useState } from 'react'
import { placeOrder } from '../api/client'
import { useAuth } from '../auth/AuthProvider'
import { fmtNotional, fmtPrice } from '../lib/format'

export default function OrderTicket({ symbol, book }) {
  const { user, refresh } = useAuth()
  const [side, setSide] = useState('BUY')
  const [otype, setOtype] = useState('LIMIT')
  const [qty, setQty] = useState(10)
  const [price, setPrice] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const [err, setErr] = useState(null)

  if (!user) {
    return (
      <div className="ob-ticket muted">
        Sign in on Settings to paper-trade against the live CLOB.
      </div>
    )
  }

  const mid = book?.mid ?? book?.last
  const suggest =
    side === 'BUY' ? book?.best_ask ?? mid : book?.best_bid ?? mid

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setErr(null)
    setMsg(null)
    try {
      const body = {
        symbol,
        side,
        type: otype,
        quantity: Number(qty),
        price: otype === 'LIMIT' ? Number(price || suggest) : undefined,
      }
      const res = await placeOrder(body)
      setMsg(`Queued ${res.order?.side} ${res.order?.quantity} ${symbol}`)
      await refresh()
    } catch (ex) {
      setErr(ex.message || 'Order failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="ob-ticket" onSubmit={submit}>
      <div className="ob-ticket-head">
        <strong>Paper ticket</strong>
        <span className="muted mono">{symbol}</span>
      </div>
      <div className="ob-ticket-row">
        <button type="button" className={side === 'BUY' ? 'active bull' : ''} onClick={() => setSide('BUY')}>
          Buy
        </button>
        <button type="button" className={side === 'SELL' ? 'active bear' : ''} onClick={() => setSide('SELL')}>
          Sell
        </button>
        <button type="button" className={otype === 'LIMIT' ? 'active' : ''} onClick={() => setOtype('LIMIT')}>
          Limit
        </button>
        <button type="button" className={otype === 'MARKET' ? 'active' : ''} onClick={() => setOtype('MARKET')}>
          Market
        </button>
      </div>
      <label className="ob-ticket-field">
        Qty
        <input
          className="mono"
          type="number"
          min={1}
          max={5000}
          value={qty}
          onChange={(e) => setQty(e.target.value)}
        />
      </label>
      {otype === 'LIMIT' && (
        <label className="ob-ticket-field">
          Price
          <input
            className="mono"
            type="number"
            step="0.01"
            placeholder={suggest != null ? fmtPrice(suggest) : ''}
            value={price}
            onChange={(e) => setPrice(e.target.value)}
          />
        </label>
      )}
      <div className="ob-ticket-meta muted mono">
        Mid {fmtPrice(mid)} · Est {fmtNotional(Number(qty) * Number(price || suggest || 0))}
      </div>
      <button type="submit" className="ob-ticket-submit" disabled={busy || !symbol}>
        {busy ? 'Sending…' : `Send ${side}`}
      </button>
      {msg && <div className="ob-ticket-msg bull">{msg}</div>}
      {err && <div className="ob-ticket-msg bear">{err}</div>}
    </form>
  )
}
