import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { getLiveListings, getLiveSnapshot } from '../api/client'
import Panel from '../components/ui/Panel'
import EmptyState from '../components/ui/EmptyState'
import Skeleton from '../components/ui/Skeleton'
import { fmtInt, fmtPrice } from '../lib/format'

export default function Markets() {
  const [listings, setListings] = useState([])
  const [books, setBooks] = useState({})
  const [sector, setSector] = useState('ALL')
  const [selected, setSelected] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const [list, snap] = await Promise.all([
          getLiveListings(),
          getLiveSnapshot().catch(() => null),
        ])
        if (cancelled) return
        setListings(list.listings || [])
        setBooks(snap?.books || {})
        setError(null)
      } catch (err) {
        if (!cancelled) setError(err.message || 'Failed to load markets')
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    load()
    const id = setInterval(load, 4000)
    return () => {
      cancelled = true
      clearInterval(id)
    }
  }, [])

  const sectors = useMemo(() => {
    const set = new Set(listings.map((l) => l.sector).filter(Boolean))
    return ['ALL', ...[...set].sort()]
  }, [listings])

  const rows = useMemo(() => {
    const filtered = sector === 'ALL' ? listings : listings.filter((l) => l.sector === sector)
    return filtered
  }, [listings, sector])

  const detail = selected
    ? listings.find((l) => l.symbol === selected) || null
    : null
  const book = selected ? books[selected] : null

  return (
    <div className="ob-markets-page" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div>
        <div className="ob-overview-kicker">OpenBook · listings</div>
        <h1 className="ob-overview-title">Markets</h1>
        <div className="ob-overview-sub">
          Profile-backed universe with live marks. Open a name for writeup, products, and rivals.
        </div>
      </div>
      {error && <div className="ob-banner error">{error}</div>}

      <div className="ob-tf-group ob-sector-chips" role="group" aria-label="Sector">
        {sectors.map((s) => (
          <button key={s} type="button" className={sector === s ? 'active' : ''} onClick={() => setSector(s)}>
            {s === 'ALL' ? 'All' : s}
          </button>
        ))}
      </div>

      <div className="ob-portfolio-grid">
        <Panel title={`${rows.length} instruments`}>
          {loading && !rows.length ? (
            <Skeleton height={240} />
          ) : !rows.length ? (
            <EmptyState title="No listings" detail="Profiles load from /live/listings." />
          ) : (
            <div style={{ overflow: 'auto', maxHeight: 520 }}>
              <table className="ob-table">
                <thead>
                  <tr>
                    <th>Symbol</th>
                    <th>Sector</th>
                    <th>Style</th>
                    <th className="num">Mid</th>
                    <th className="num">Vol</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((l) => {
                    const b = books[l.symbol] || {}
                    return (
                      <tr
                        key={l.symbol}
                        onClick={() => setSelected(l.symbol)}
                        style={{ cursor: 'pointer' }}
                        className={selected === l.symbol ? 'is-selected' : ''}
                      >
                        <td className="ticker">{l.symbol}</td>
                        <td className="muted">{l.sector}</td>
                        <td className="muted">{l.style}</td>
                        <td className="num mono">{fmtPrice(b.mid ?? b.last)}</td>
                        <td className="num mono">{fmtInt(b.volume)}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        <Panel
          title={detail ? detail.symbol : 'Instrument'}
          action={
            detail ? (
              <Link className="ob-agents-terminal-link" to={`/?symbol=${encodeURIComponent(detail.symbol)}`}>
                Terminal
              </Link>
            ) : null
          }
        >
          {!detail ? (
            <EmptyState title="Select a symbol" detail="Click a row to read the company profile." />
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10, fontSize: 13 }}>
              <div>
                <strong>{detail.name}</strong>
                <div className="muted">{detail.tagline}</div>
              </div>
              <div className="mono muted">
                Mid {fmtPrice(book?.mid ?? book?.last)} · Bid {fmtPrice(book?.best_bid)} · Ask{' '}
                {fmtPrice(book?.best_ask)}
              </div>
              <p style={{ margin: 0, lineHeight: 1.45, whiteSpace: 'pre-wrap' }}>{detail.writeup}</p>
              {!!(detail.products || []).length && (
                <div>
                  <div className="muted" style={{ marginBottom: 4 }}>
                    Products
                  </div>
                  <div>{detail.products.join(' · ')}</div>
                </div>
              )}
              {!!(detail.rivals || []).length && (
                <div>
                  <div className="muted" style={{ marginBottom: 4 }}>
                    Rivals
                  </div>
                  <div className="mono">
                    {detail.rivals.map((r) => (
                      <button
                        key={r}
                        type="button"
                        className="ticker"
                        style={{ marginRight: 8, background: 'none', border: 'none', cursor: 'pointer', color: 'inherit' }}
                        onClick={() => setSelected(r)}
                      >
                        {r}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </Panel>
      </div>
    </div>
  )
}
