import { useMemo, useState } from 'react'
import './App.css'
import { useLive } from './hooks/useLive'
import { useSession } from './hooks/useSession'
import { useDayReplay } from './hooks/useDayReplay'
import { useArchive } from './hooks/useArchive'
import PriceChart from './components/PriceChart'
import OrderBook from './components/OrderBook'
import Tape from './components/Tape'
import Headlines from './components/Headlines'
import AgentRadar from './components/AgentRadar'
import Scrubber from './components/Scrubber'
import DaySummaryCard from './components/DaySummaryCard'
import { fmtPct, fmtPrice, tickToLabel } from './lib/format'

export default function App() {
  const [mode, setMode] = useState('live') // live | archive
  const session = useSession()
  const live = useLive(mode === 'live' && session.isOpen)
  const archive = useArchive(mode === 'archive')

  const closedDayId = session.latestDay?.run_id || null
  const dayReplay = useDayReplay(mode === 'live' && session.isClosed ? closedDayId : null, {
    autoPlay: true,
    defaultSpeed: 16,
  })

  const afterHours = mode === 'live' && session.isClosed
  const isArchive = mode === 'archive'
  const isLiveOpen = mode === 'live' && session.isOpen

  const desk = useMemo(() => {
    if (afterHours) return dayReplay
    if (isArchive) return archive.active
    return live
  }, [afterHours, dayReplay, isArchive, archive.active, live])

  const symbols = desk.symbols || []
  const symbol = desk.symbol
  const setSymbol = desk.setSymbol
  const book = desk.book
  const snapshot = desk.snapshot
  const series = desk.series
  const strategies = desk.strategies || []
  const lastPrice = desk.lastPrice
  const change = desk.change
  const tick = desk.tick
  const error = afterHours
    ? dayReplay.error || session.error
    : isArchive
      ? archive.active.error || archive.listError
      : live.error || session.error
  const busy = afterHours
    ? dayReplay.busy
    : isArchive
      ? archive.active.busy
      : false
  const phase = afterHours
    ? 'closed'
    : isArchive
      ? book?.session_phase || 'continuous'
      : live.phase || session.phase
  const halted = Boolean(book?.halted)
  const stress = book?.liquidity_stress ?? 1
  const summary = afterHours
    ? dayReplay.summary || session.latestSummary
    : session.latestSummary

  const showScrubber = afterHours || isArchive
  const scrub = afterHours ? dayReplay : isArchive ? archive.active : null

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-kicker">Artificial Exchange</div>
          <h1>Midnight Desk</h1>
          <p>
            {afterHours
              ? 'Market closed — last session replay and daily summary.'
              : isArchive
                ? 'Replay recorded batch runs and live session days.'
                : 'Live simulated market — agents trade on the wall clock.'}
          </p>
        </div>

        <div className="sidebar-section">
          <h2>Mode</h2>
          <div className="mode-toggle">
            <button
              type="button"
              className={`mode-btn ${mode === 'live' ? 'active' : ''}`}
              onClick={() => setMode('live')}
            >
              Desk
            </button>
            <button
              type="button"
              className={`mode-btn ${mode === 'archive' ? 'active' : ''}`}
              onClick={() => setMode('archive')}
            >
              Archive
            </button>
          </div>
          {mode === 'live' && session.isOpen && (
            <div className="live-meta mono">
              <div className={`live-dot ${live.connected ? 'on' : ''}`} />
              {live.connected ? 'stream connected' : 'connecting…'}
              {session.phase && <span>· {session.phase}</span>}
            </div>
          )}
          {afterHours && (
            <div className="live-meta mono">
              <div className="live-dot" />
              closed · replay {closedDayId || '—'}
            </div>
          )}
        </div>

        {isArchive && (
          <div className="sidebar-section">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h2>Archives</h2>
              <button type="button" className="btn btn-ghost" onClick={archive.refresh}>
                Refresh
              </button>
            </div>
            {archive.loading && <div className="muted" style={{ fontSize: 12 }}>Loading…</div>}
            {archive.listError && <div className="banner error">{archive.listError}</div>}
            {!archive.loading && archive.items.length === 0 && (
              <div className="banner">
                No archives yet. Record a batch run or wait for a live session day:
                <div className="mono" style={{ marginTop: 8, color: 'var(--text)' }}>
                  python main.py --days 5 --seed 42 --record
                </div>
              </div>
            )}
            <div className="run-list">
              {archive.items.map((item) => (
                <button
                  key={`${item.kind}-${item.id}`}
                  type="button"
                  className={`run-item ${archive.selectedId === item.id ? 'active' : ''}`}
                  onClick={() => archive.setSelectedId(item.id)}
                >
                  <div className="run-id mono">{item.label}</div>
                  <div className="run-meta mono">
                    <span>{item.kind === 'day' ? 'session' : 'batch'}</span>
                    <span>{item.meta}</span>
                  </div>
                </button>
              ))}
            </div>
          </div>
        )}

        {mode === 'live' && (
          <div className="sidebar-section">
            <h2>Session</h2>
            <div className="banner">
              {session.sessionMode === 'always_open'
                ? 'Demo calendar: always_open (24/7 continuous).'
                : 'NYSE calendar: 9:30–4:00 ET on trading days.'}{' '}
              Switch with <span className="mono">ASE_SESSION</span>.
            </div>
            {afterHours && (
              <div style={{ marginTop: 10 }}>
                <div className="muted" style={{ fontSize: 11, marginBottom: 6 }}>
                  Last close · {symbol || '—'}
                </div>
                <DaySummaryCard summary={summary} symbol={symbol} />
              </div>
            )}
          </div>
        )}

        <div className="sidebar-foot">
          {session.label}
          <br />
          Public observation only — no company internals or true FV.
        </div>
      </aside>

      <main className="main">
        <header className="topbar">
          <div>
            <div className="symbol-row">
              {symbols.map((s) => (
                <button
                  key={s}
                  type="button"
                  className={`symbol-chip ${symbol === s ? 'active' : ''}`}
                  onClick={() => setSymbol(s)}
                >
                  {s}
                </button>
              ))}
            </div>
            <div className="status-row" style={{ marginTop: 8 }}>
              <span
                className={`pill ${
                  halted ? 'pill-halt' : afterHours ? 'pill-closed' : 'pill-open'
                }`}
              >
                {halted
                  ? 'HALTED'
                  : afterHours
                    ? 'CLOSED · REPLAY'
                    : phase === 'continuous'
                      ? isLiveOpen
                        ? 'LIVE OPEN'
                        : 'MARKET OPEN'
                      : String(phase || '—').replaceAll('_', ' ').toUpperCase()}
              </span>
              {stress > 1.05 && (
                <span className="pill pill-warn">LIQUIDITY STRESS {stress.toFixed(2)}x</span>
              )}
              {isLiveOpen && (
                <span className="pill mono">
                  seq {tick} · {session.sessionMode}
                </span>
              )}
              {afterHours && closedDayId && (
                <span className="pill mono">
                  {closedDayId} · {tickToLabel(tick)}
                </span>
              )}
              {isArchive && archive.selectedId && (
                <span className="pill mono">
                  {archive.isDay ? 'session' : 'batch'} · {archive.selectedId} ·{' '}
                  {tickToLabel(tick)}
                </span>
              )}
              {busy && <span className="pill muted">syncing</span>}
            </div>
          </div>

          <div className="quote-block mono">
            <div className="last">{fmtPrice(lastPrice)}</div>
            <div className={`chg ${change == null ? 'muted' : change >= 0 ? 'bull' : 'bear'}`}>
              {fmtPct(change)}
            </div>
          </div>
        </header>

        {error && <div className="banner error">{error}</div>}
        {isArchive && !archive.selectedId && !archive.loading && !error && (
          <div className="banner">Select an archive to begin.</div>
        )}
        {afterHours && !closedDayId && !error && (
          <div className="banner">
            No completed live session yet. When the market is closed after a trading day, the last
            session replays here automatically.
          </div>
        )}

        <section className="workspace">
          <div className="panel chart-panel">
            <div className="panel-header">
              <span>{symbol || '—'} · Mid</span>
              <span className="mono">
                {book?.time_label || (isLiveOpen ? 'live' : tickToLabel(tick))}
              </span>
            </div>
            <div className="panel-body" style={{ padding: 0 }}>
              <PriceChart
                series={series}
                tick={tick}
                auctions={series?.auctions || []}
                halts={series?.halts || []}
              />
            </div>
          </div>

          <div className="panel book-panel">
            <div className="panel-header">
              <span>Order book</span>
              <span className="mono">
                {fmtPrice(book?.best_bid)} / {fmtPrice(book?.best_ask)}
              </span>
            </div>
            <div className="panel-body">
              <OrderBook book={book} />
            </div>
          </div>

          <div className="panel tape-panel">
            <div className="panel-header">
              <span>Time & sales</span>
              <span>{snapshot?.tape?.length || 0} recent</span>
            </div>
            <div className="panel-body">
              <Tape tape={snapshot?.tape || []} symbol={symbol} />
            </div>
          </div>

          <div className="side-stack">
            <div className="panel">
              <div className="panel-header">
                <span>Headlines</span>
              </div>
              <div className="panel-body">
                <Headlines headlines={snapshot?.headlines || []} symbol={symbol} />
              </div>
            </div>
            <div className="panel">
              <div className="panel-header">
                <span>{afterHours ? 'Day summary / agents' : 'Agent radar'}</span>
                <span>strategy level</span>
              </div>
              <div className="panel-body">
                {afterHours ? (
                  <DaySummaryCard summary={summary} symbol={symbol} />
                ) : (
                  <AgentRadar strategies={strategies} />
                )}
              </div>
            </div>
          </div>
        </section>

        {showScrubber && scrub && (
          <Scrubber
            tick={tick}
            minTick={scrub.minTick}
            maxTick={scrub.maxTick}
            playing={scrub.playing}
            speed={scrub.speed}
            speeds={scrub.speeds}
            onSeek={(t) => {
              scrub.setPlaying(false)
              scrub.seekTo(t)
            }}
            onTogglePlay={() => scrub.setPlaying((p) => !p)}
            onSpeed={scrub.setSpeed}
            busy={busy}
          />
        )}
      </main>
    </div>
  )
}
