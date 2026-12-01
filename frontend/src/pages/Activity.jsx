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
  const [fillsError, setFillsError] = useState(null)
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
            if (!cancelled) {
              setFills(mine.fills || [])
              setFillsError(null)
            }
          } catch (err) {
            if (!cancelled) {
              setFills([])
              setFillsError(err.message || 'Failed to load paper fills')
            }
          }
        } else if (!cancelled) {
          setFills([])
          setFillsError(null)
        }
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
    <div className="ob-activity-page">
      <div className="ob-page-header">
        <h1 className="ob-overview-title">Activity</h1>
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
        <Panel title="Public Feed">
          {loading && !feed.length ? (
            <Skeleton height={280} />
          ) : !feed.length ? (
            <EmptyState title="Quiet Tape" detail="Waiting for headlines and trades." />
          ) : (
            <div className="ob-feed-scroll">
              {feed.map((e) => (
                <div key={e.id} className="ob-event-row">
                  <span className="mono muted">{tickToLabel(e.tick)}</span>
                  <span className="ob-event-kind">{e.kind}</span>
                  <div>
                    <div>
                      {e.symbol ? (
                        <Link
                          className="ticker"
                          to={`/trade?symbol=${encodeURIComponent(e.symbol)}`}
                          style={{ marginRight: 6 }}
                        >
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

        <Panel title="My Paper Fills">
          {!user ? (
            <EmptyState title="Sign In Required" detail="Open Account (top right) to enable private fill history." />
          ) : fillsError ? (
            <EmptyState title="Fills Unavailable" detail={fillsError} />
          ) : !fills.length ? (
            <EmptyState title="No Fills Yet" detail="Place paper orders from the Trade tab." />
          ) : (
            <div className="ob-feed-scroll">
              {[...fills].reverse().map((f, i) => (
                <div key={`${f.order_id || i}-${f.tick}`} className="ob-event-row is-fill">
                  <span className="mono muted">{tickToLabel(f.tick)}</span>
                  <span className={String(f.side).toUpperCase() === 'BUY' ? 'bull' : 'bear'}>{f.side}</span>
                  <div className="mono">
                    <Link className="ticker" to={`/trade?symbol=${encodeURIComponent(f.symbol)}`}>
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
