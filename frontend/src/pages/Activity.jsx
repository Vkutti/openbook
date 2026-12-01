import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { getLiveSnapshot, getMyFills } from '../api/client'
import { useAuth } from '../auth/AuthProvider'
import Panel from '../components/ui/Panel'
import EmptyState from '../components/ui/EmptyState'
import Skeleton from '../components/ui/Skeleton'
import { fmtInt, fmtPrice, tickToLabel } from '../lib/format'

const SOURCES = ['ALL', 'news', 'social', 'economic', 'politics', 'competition', 'sector', 'liquidity', 'trade']

export default function Activity() {
  const { user } = useAuth()
  const [snapshot, setSnapshot] = useState(null)
  const [fills, setFills] = useState([])
  const [source, setSource] = useState('ALL')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const snap = await getLiveSnapshot()
        if (cancelled) return
        setSnapshot(snap)
        setError(null)
        if (user) {
          try {
            const mine = await getMyFills()
            if (!cancelled) setFills(mine.fills || [])
          } catch {
            if (!cancelled) setFills([])
          }
        } else if (!cancelled) setFills([])
      } catch (err) {
        if (!cancelled) setError(err.message || 'Failed to load activity')
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    load()
    const id = setInterval(load, 3000)
    return () => {
      cancelled = true
      clearInterval(id)
    }
  }, [user])

  const feed = useMemo(() => {
    const events = []
    for (const h of snapshot?.headlines || []) {
      events.push({
        id: `h-${h.tick}-${h.kind}-${h.headline}`,
        kind: h.source || 'headline',
        tick: h.tick,
        title: h.headline,
        meta: [h.kind, h.symbol || h.sector, h.sign > 0 ? 'bull' : h.sign < 0 ? 'bear' : '']
          .filter(Boolean)
          .join(' · '),
        symbol: h.symbol,
      })
    }
    for (const t of snapshot?.tape || []) {
      events.push({
        id: `t-${t.tick}-${t.symbol}-${t.price}-${t.quantity}`,
        kind: 'trade',
        tick: t.tick,
        title: `${t.symbol} ${fmtInt(t.quantity)} @ ${fmtPrice(t.price)}`,
        meta: [t.buy_type, t.sell_type].filter(Boolean).join(' → '),
        symbol: t.symbol,
      })
    }
    events.sort((a, b) => (b.tick || 0) - (a.tick || 0))
    if (source === 'ALL') return events.slice(0, 120)
    return events.filter((e) => e.kind === source).slice(0, 120)
  }, [snapshot, source])

  return (
    <div className="ob-activity-page" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div>
        <div className="ob-overview-kicker">OpenBook · tape & narrative</div>
        <h1 className="ob-overview-title">Activity</h1>
        <div className="ob-overview-sub">
          Headlines and public fills from the live day. Private paper fills appear when signed in.
        </div>
      </div>
      {error && <div className="ob-banner error">{error}</div>}

      <div className="ob-tf-group ob-sector-chips" role="group" aria-label="Source filter">
        {SOURCES.map((s) => (
          <button key={s} type="button" className={source === s ? 'active' : ''} onClick={() => setSource(s)}>
            {s}
          </button>
        ))}
      </div>

      <div className="ob-portfolio-grid">
        <Panel title="Public feed">
          {loading && !feed.length ? (
            <Skeleton height={280} />
          ) : !feed.length ? (
            <EmptyState title="Quiet tape" detail="Waiting for headlines and trades." />
          ) : (
            <div style={{ maxHeight: 520, overflow: 'auto' }}>
              {feed.map((e) => (
                <div
                  key={e.id}
                  style={{
                    display: 'grid',
                    gridTemplateColumns: '72px 72px minmax(0, 1fr)',
                    gap: 8,
                    padding: '8px 4px',
                    borderBottom: '1px solid var(--ob-border)',
                    fontSize: 12,
                  }}
                >
                  <span className="mono muted">{tickToLabel(e.tick)}</span>
                  <span className="mono muted">{e.kind}</span>
                  <div>
                    <div>
                      {e.symbol ? (
                        <Link className="ticker" to={`/?symbol=${encodeURIComponent(e.symbol)}`} style={{ marginRight: 6 }}>
                          {e.symbol}
                        </Link>
                      ) : null}
                      {e.title}
                    </div>
                    {e.meta && <div className="muted">{e.meta}</div>}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Panel>

        <Panel title="My paper fills">
          {!user ? (
            <EmptyState title="Sign in required" detail="Open Settings to enable private fill history." />
          ) : !fills.length ? (
            <EmptyState title="No fills yet" detail="Place paper orders from the Terminal ticket." />
          ) : (
            <div style={{ maxHeight: 520, overflow: 'auto' }}>
              {[...fills].reverse().map((f, i) => (
                <div
                  key={`${f.order_id || i}-${f.tick}`}
                  style={{
                    display: 'grid',
                    gridTemplateColumns: '64px 48px minmax(0, 1fr)',
                    gap: 8,
                    padding: '8px 4px',
                    borderBottom: '1px solid var(--ob-border)',
                    fontSize: 12,
                  }}
                >
                  <span className="mono muted">{tickToLabel(f.tick)}</span>
                  <span className={f.side === 'BUY' ? 'bull' : 'bear'}>{f.side}</span>
                  <div className="mono">
                    <Link className="ticker" to={`/?symbol=${encodeURIComponent(f.symbol)}`}>
                      {f.symbol}
                    </Link>{' '}
                    {fmtInt(f.quantity)}
                    {f.price != null ? ` @ ${fmtPrice(f.price)}` : ''}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>
    </div>
  )
}
