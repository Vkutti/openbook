import { useState } from 'react'
import { useOutletContext } from 'react-router-dom'
import { placeOrder } from '../api/client'
import { useAuth } from '../auth/AuthProvider'
import { fmtInt, fmtNotional, fmtPrice } from '../lib/format'

export default function OrderTicket({
  symbol,
  book,
  onSubmitted,
  variant = 'default',
  portfolio: portfolioProp,
  disabled = false,
  disabledReason = null,
}) {
  const { user, portfolio: authPortfolio, refresh } = useAuth()
  const outlet = useOutletContext() || {}
  const [side, setSide] = useState('BUY')
  const [otype, setOtype] = useState('LIMIT')
  const [qty, setQty] = useState(10)
  const [price, setPrice] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const [err, setErr] = useState(null)
  const desk = variant === 'desk'
  const portfolio = portfolioProp || authPortfolio

  if (!user) {
    return (
      <div className="ob-ticket muted">
        <button type="button" className="ob-account-linkbtn" onClick={() => outlet.openAccount?.()}>
          Sign in via Account
        </button>{' '}
        to paper-trade against the live CLOB.
      </div>
    )
  }

  const mid = book?.mid ?? book?.last
  const suggest = side === 'BUY' ? book?.best_ask ?? mid : book?.best_bid ?? mid
  const cash = portfolio?.equity?.buying_power ?? portfolio?.equity?.cash
  const reserved = portfolio?.equity?.reserved_cash
  const pos = (portfolio?.holdings || []).find((h) => h.symbol === symbol)
  const owned = pos?.shares ?? 0
  const est = Number(qty) * Number(price || suggest || 0)

  async function submit(e) {
    e.preventDefault()
    if (disabled) return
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
      const oid = res.order?.order_id
      setMsg(`Queued ${res.order?.side} ${res.order?.quantity} ${symbol}${oid ? ` · ${oid.slice(0, 8)}` : ''}`)
      await refresh({ withPortfolio: true, awaitPortfolio: true })
      onSubmitted?.(res)
    } catch (ex) {
      setErr(ex.message || 'Order failed')
    } finally {
      setBusy(false)
    }
  }

  const meta = (
    <div className="ob-ticket-meta muted mono">
      {desk ? (
        <>
          <span>Est {fmtNotional(est)}</span>
          {cash != null && <span>BP {fmtNotional(cash)}</span>}
          {reserved != null && reserved > 0 && <span>Rsv {fmtNotional(reserved)}</span>}
          <span>Pos {fmtInt(owned)}</span>
        </>
      ) : (
        <>
          Mid {fmtPrice(mid)} · Est {fmtNotional(est)}
          {cash != null && <> · BP {fmtNotional(cash)}</>}
          {reserved != null && reserved > 0 && <> · Rsv {fmtNotional(reserved)}</>}
          {owned > 0 && <> · Pos {fmtInt(owned)}</>}
        </>
      )}
    </div>
  )

  if (desk) {
    return (
      <form className="ob-ticket ob-ticket-desk" onSubmit={submit}>
        <div className="ob-ticket-toggles">
          <div className="ob-ticket-side" role="group" aria-label="Side">
            <button type="button" className={side === 'BUY' ? 'active bull' : ''} onClick={() => setSide('BUY')}>
              Buy
            </button>
            <button type="button" className={side === 'SELL' ? 'active bear' : ''} onClick={() => setSide('SELL')}>
              Sell
            </button>
          </div>
          <div className="ob-ticket-type" role="group" aria-label="Order type">
            <button type="button" className={otype === 'LIMIT' ? 'active' : ''} onClick={() => setOtype('LIMIT')}>
              Limit
            </button>
            <button type="button" className={otype === 'MARKET' ? 'active' : ''} onClick={() => setOtype('MARKET')}>
              Market
            </button>
          </div>
        </div>

        <div className="ob-ticket-fields">
          <label className="ob-ticket-field">
            Quantity
            <input
              className="mono"
              type="number"
              min={1}
              max={5000}
              value={qty}
              onChange={(e) => setQty(e.target.value)}
              required
            />
          </label>
          {otype === 'LIMIT' ? (
            <label className="ob-ticket-field">
              Limit price
              <input
                className="mono"
                type="number"
                step="0.01"
                placeholder={suggest != null ? String(suggest) : ''}
                value={price}
                onChange={(e) => setPrice(e.target.value)}
              />
            </label>
          ) : (
            <label className="ob-ticket-field">
              Est. price
              <input className="mono" type="text" value={suggest != null ? fmtPrice(suggest) : '—'} disabled readOnly />
            </label>
          )}
        </div>

        {meta}

        <button
          type="submit"
          className={`ob-ticket-submit ${side === 'BUY' ? 'is-buy' : 'is-sell'}`}
          disabled={busy || disabled || !symbol}
        >
          {busy ? 'Sending…' : `${side === 'BUY' ? 'Buy' : 'Sell'} ${symbol || ''}`}
        </button>
        {disabled && disabledReason && <div className="ob-ticket-msg muted">{disabledReason}</div>}
        {(msg || err) && (
          <div className={`ob-ticket-msg ${err ? 'bear' : 'bull'}`}>{err || msg}</div>
        )}
      </form>
    )
  }

  return (
    <form className="ob-ticket" onSubmit={submit}>
      <div className="ob-ticket-head">
        <strong>Paper Ticket</strong>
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
      {meta}
      <button type="submit" className="ob-ticket-submit" disabled={busy || disabled || !symbol}>
        {busy ? 'Sending…' : `Send ${side}`}
      </button>
      {disabled && disabledReason && <div className="ob-ticket-msg muted">{disabledReason}</div>}
      {msg && <div className="ob-ticket-msg bull">{msg}</div>}
      {err && <div className="ob-ticket-msg bear">{err}</div>}
    </form>
  )
}
