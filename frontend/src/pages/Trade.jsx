import { useEffect, useMemo, useState } from 'react'
import { Link, useOutletContext, useSearchParams } from 'react-router-dom'
import { getLiveSnapshot } from '../api/client'
import { useAuth } from '../auth/AuthProvider'
import OpenOrdersTable from '../components/OpenOrdersTable'
import OrderTicket from '../components/OrderTicket'
import Metric from '../components/ui/Metric'
import StatusPill from '../components/ui/StatusPill'
import { useMyPortfolio } from '../hooks/useMyPortfolio'
import { fmtInt, fmtNotional, fmtPrice } from '../lib/format'

export default function Trade() {
  const { user } = useAuth()
  const outlet = useOutletContext() || {}
  const [searchParams, setSearchParams] = useSearchParams()
  const mine = useMyPortfolio(2500)
  const [snapshot, setSnapshot] = useState(null)
  const [snapErr, setSnapErr] = useState(null)

  const symbols = useMemo(() => {
    const fromLive = snapshot?.symbols || Object.keys(snapshot?.books || {})
    if (fromLive?.length) return fromLive
    return outlet.symbols || []
  }, [snapshot, outlet.symbols])

  const symbol = (searchParams.get('symbol') || symbols[0] || '').toUpperCase()
  const book = snapshot?.books?.[symbol] || null
  const position = mine.holdings.find((h) => h.symbol === symbol)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const snap = await getLiveSnapshot()
        if (cancelled) return
        setSnapshot(snap)
        setSnapErr(null)
      } catch (err) {
        if (!cancelled) setSnapErr(err.message || 'Live book unavailable')
      }
    }
    load()
    const id = setInterval(load, 2000)
    return () => {
      cancelled = true
      clearInterval(id)
    }
  }, [])

  useEffect(() => {
    if (!symbol && symbols[0]) {
      setSearchParams({ symbol: symbols[0] }, { replace: true })
    }
  }, [symbol, symbols, setSearchParams])

  function selectSymbol(next) {
    setSearchParams({ symbol: next })
  }

  if (!user) {
    return (
      <div className="ob-trade-page">
        <div className="ob-trade-signed-out">
          <h1 className="ob-overview-title">Trade</h1>
          <p className="muted" style={{ margin: 0, lineHeight: 1.5 }}>
            Sign in to open a paper wallet and invest against the live book.
          </p>
          <button type="button" className="ob-ticket-submit" onClick={() => outlet.openAccount?.()}>
            Open Account
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="ob-trade-page">
      <header className="ob-trade-header">
        <h1 className="ob-overview-title">Trade</h1>
        <div className="ob-trade-header-meta">
          <StatusPill tone={snapErr ? 'offline' : 'live'} pulse={!snapErr}>
            {snapErr ? 'Book Offline' : 'Live Book'}
          </StatusPill>
          {mine.error && (
            <StatusPill tone="offline">Wallet Offline</StatusPill>
          )}
          <Link to="/portfolio" className="ob-trade-wallet-link">
            Paper Wallet
          </Link>
        </div>
      </header>

      <div className="ob-trade-metrics" aria-label="Paper Equity">
        <Metric label="Buying Power" value={mine.equity.buying_power ?? mine.equity.cash} format="notional" />
        <Metric label="Cash" value={mine.equity.cash} format="notional" />
        <Metric label="Reserved" value={mine.equity.reserved_cash ?? 0} format="notional" />
        <Metric label="MTM" value={mine.equity.mtm} format="notional" />
        <Metric label="Securities" value={mine.equity.securities_value} format="notional" />
      </div>

      <div className="ob-trade-desk">
        <aside className="ob-trade-rail" aria-label="Instruments">
          <div className="ob-trade-rail-label">Instruments</div>
          <div className="ob-trade-symbol-list" role="listbox" aria-label="Symbols">
            {!symbols.length ? (
              <div className="ob-trade-empty">Waiting for Live Symbols…</div>
            ) : (
              symbols.map((s) => {
                const b = snapshot?.books?.[s]
                const mid = b?.mid ?? b?.last
                const active = s === symbol
                return (
                  <button
                    key={s}
                    type="button"
                    role="option"
                    aria-selected={active}
                    className={`ob-trade-symbol${active ? ' active' : ''}`}
                    onClick={() => selectSymbol(s)}
                  >
                    <span className="ob-trade-symbol-ticker">{s}</span>
                    <span className="ob-trade-symbol-mid">{fmtPrice(mid)}</span>
                  </button>
                )
              })
            )}
          </div>
        </aside>

        <section className="ob-trade-focus" aria-label="Order ticket">
          <div className="ob-trade-instrument">
            <div className="ob-trade-instrument-top">
              <div className="ob-trade-symbol-hero mono">{symbol || '—'}</div>
              <div className="ob-trade-pos-chip">
                {position
                  ? `${fmtInt(position.shares)} sh · ${fmtNotional(position.market_value)}`
                  : 'Flat'}
              </div>
            </div>
            <div className="ob-trade-quotes">
              <div className="ob-trade-quote is-bid">
                <span className="ob-trade-quote-label">Bid</span>
                <span className="ob-trade-quote-value">{fmtPrice(book?.best_bid)}</span>
              </div>
              <div className="ob-trade-quote">
                <span className="ob-trade-quote-label">Mid</span>
                <span className="ob-trade-quote-value">{fmtPrice(book?.mid ?? book?.last)}</span>
              </div>
              <div className="ob-trade-quote is-ask">
                <span className="ob-trade-quote-label">Ask</span>
                <span className="ob-trade-quote-value">{fmtPrice(book?.best_ask)}</span>
              </div>
            </div>
          </div>

          <div className="ob-trade-ticket-wrap" key={symbol}>
            <OrderTicket
              variant="desk"
              symbol={symbol}
              book={book}
              portfolio={mine.data}
              onSubmitted={() => mine.refresh()}
            />
          </div>
        </section>

        <aside className="ob-trade-side" aria-label="Positions and orders">
          <div className="ob-trade-side-block ob-trade-holdings">
            <div className="ob-trade-side-label">Positions</div>
            <div className="ob-trade-side-body">
              {!mine.holdings.length ? (
                <div className="ob-trade-empty">No Positions Yet. Filled buys land here.</div>
              ) : (
                <table className="ob-table">
                  <thead>
                    <tr>
                      <th>Sym</th>
                      <th className="num">Qty</th>
                      <th className="num">Mark</th>
                      <th className="num">Value</th>
                    </tr>
                  </thead>
                  <tbody>
                    {mine.holdings.map((h) => (
                      <tr
                        key={h.symbol}
                        className={`is-clickable${h.symbol === symbol ? ' is-selected' : ''}`}
                        onClick={() => selectSymbol(h.symbol)}
                      >
                        <td className="mono">{h.symbol}</td>
                        <td className="num mono">{fmtInt(h.shares)}</td>
                        <td className="num mono">{fmtPrice(h.mark)}</td>
                        <td className="num mono">{fmtNotional(h.market_value)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>

          <div className="ob-trade-side-block">
            <div className="ob-trade-side-label">Working Orders</div>

            <div className="ob-trade-side-body">
              <OpenOrdersTable
                compact
                orders={mine.openOrders}
                onChanged={() => mine.refresh()}
              />
              {mine.ordersError && (
                <div className="bear" style={{ fontSize: 11, padding: '4px 6px' }}>
                  {mine.ordersError}
                </div>
              )}
              {!!mine.inbound?.length && (
                <div className="ob-trade-queue mono">
                  {mine.inbound.slice(0, 5).map((row) => (
                    <div key={row.id || `${row.action}-${row.enqueued_at}-${row.symbol}`}>
                      {row.status} · {row.action || 'submit'} · {row.side || '—'} {row.symbol}
                      {row.error ? ` · ${row.error}` : ''}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </aside>
      </div>
    </div>
  )
}
