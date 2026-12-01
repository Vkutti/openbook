import { fmtInt, fmtPrice } from '../lib/format'

export default function OrderBook({ book }) {
  const bids = [...(book?.bid_depth || [])]
  const asks = [...(book?.ask_depth || [])].reverse()
  const maxQty = Math.max(
    1,
    ...bids.map(([, q]) => q || 0),
    ...asks.map(([, q]) => q || 0),
  )

  return (
    <div className="book">
      <div className="book-head mono">
        <span>Price</span>
        <span>Size</span>
        <span>Total</span>
      </div>
      <div className="book-asks">
        {asks.length === 0 && <div className="book-empty muted">No Asks</div>}
        {asks.map(([price, qty]) => (
          <Row
            key={`a-${price}`}
            price={price}
            qty={qty}
            maxQty={maxQty}
            side="ask"
          />
        ))}
      </div>
      <div className="book-spread mono">
        <div>
          <span className="muted">Spread</span>{' '}
          {fmtPrice(book?.spread)}{' '}
          <span className="muted">
            ({book?.best_bid != null && book?.best_ask != null
              ? (((book.best_ask - book.best_bid) / ((book.best_ask + book.best_bid) / 2)) * 10000).toFixed(1)
              : '—'}{' '}
            bps)
          </span>
        </div>
        <div className="book-mid">
          Mid <strong>{fmtPrice(book?.mid ?? book?.last)}</strong>
        </div>
      </div>
      <div className="book-bids">
        {bids.length === 0 && <div className="book-empty muted">No Bids</div>}
        {bids.map(([price, qty]) => (
          <Row
            key={`b-${price}`}
            price={price}
            qty={qty}
            maxQty={maxQty}
            side="bid"
          />
        ))}
      </div>
    </div>
  )
}

function Row({ price, qty, maxQty, side }) {
  const width = `${Math.max(4, (qty / maxQty) * 100)}%`
  return (
    <div className={`book-row ${side}`}>
      <div className="book-bar" style={{ width }} />
      <span className={`mono price ${side === 'bid' ? 'bull' : 'bear'}`}>
        {fmtPrice(price)}
      </span>
      <span className="mono">{fmtInt(qty)}</span>
      <span className="mono muted">{fmtInt(qty)}</span>
    </div>
  )
}
