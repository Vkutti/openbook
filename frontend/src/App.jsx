import { useState } from 'react'
import './App.css'
import { useReplay } from './hooks/useReplay'
import { useLive } from './hooks/useLive'
import PriceChart from './components/PriceChart'
import OrderBook from './components/OrderBook'
import Tape from './components/Tape'
import Headlines from './components/Headlines'
import AgentRadar from './components/AgentRadar'
import Scrubber from './components/Scrubber'
import { fmtPct, fmtPrice, tickToLabel } from './lib/format'

export default function App() {
  const [mode, setMode] = useState('live')
  const replay = useReplay()
  const live = useLive(mode === 'live')

  const isLive = mode === 'live'
  const symbols = isLive ? live.symbols : replay.symbols
  const symbol = isLive ? live.symbol : replay.symbol
  const setSymbol = isLive ? live.setSymbol : replay.setSymbol
  const book = isLive ? live.book : replay.book
  const snapshot = isLive ? live.snapshot : replay.snapshot
  const series = isLive ? live.series : replay.series
  const strategies = isLive ? live.strategies : replay.strategies
  const lastPrice = isLive ? live.lastPrice : replay.lastPrice
  const change = isLive ? live.change : replay.change
  const tick = isLive ? live.tick : replay.tick
  const error = isLive ? live.error : replay.error
  const busy = isLive ? false : replay.busy
  const phase = isLive ? live.phase : book?.session_phase || 'continuous'
  const halted = Boolean(book?.halted)
  const stress = book?.liquidity_stress ?? 1

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-kicker">Artificial Exchange</div>
          <h1>Midnight Desk</h1>
          <p>
            {isLive
              ? 'Live simulated market — agents trade on wall clock.'
              : 'Replay recorded sessions — chart, book, tape, and agent flow.'}
          </p>
        </div>

        <div className="sidebar-section">
          <h2>Mode</h2>
          <div className="mode-toggle">
            <button
              type="button"
              className={`mode-btn ${isLive ? 'active' : ''}`}
              onClick={() => setMode('live')}
            >
              Live
            </button>
            <button
              type="button"
              className={`mode-btn ${!isLive ? 'active' : ''}`}
              onClick={() => setMode('replay')}
            >
              Replay
            </button>
          </div>
          {isLive && (
            <div className="live-meta mono">
              <div className={`live-dot ${live.connected ? 'on' : ''}`} />
              {live.connected ? 'stream connected' : 'connecting…'}
              {live.status?.phase && <span>· {live.status.phase}</span>}
            </div>
          )}
        </div>

        {!isLive && (
          <div className="sidebar-section">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h2>Recorded runs</h2>
              <button type="button" className="btn btn-ghost" onClick={replay.refreshRuns}>
                Refresh
              </button>
            </div>
            {replay.loadingRuns && <div className="muted" style={{ fontSize: 12 }}>Loading…</div>}
            {replay.runsError && <div className="banner error">{replay.runsError}</div>}
            {!replay.loadingRuns && replay.runs.length === 0 && (
              <div className="banner">
                No runs yet. Record one:
                <div className="mono" style={{ marginTop: 8, color: 'var(--text)' }}>
                  python main.py --days 5 --seed 42 --record
                </div>
              </div>
            )}
            <div className="run-list">
              {replay.runs.map((r) => (
                <button
                  key={r.run_id}
                  type="button"
                  className={`run-item ${replay.runId === r.run_id ? 'active' : ''}`}
                  onClick={() => replay.setRunId(r.run_id)}
                >
                  <div className="run-id mono">{r.run_id}</div>
                  <div className="run-meta mono">
                    <span>seed {r.seed ?? '—'}</span>
                    <span>{r.days ?? '—'}d</span>
                    <span>{r.event_count ?? 0} ev</span>
                  </div>
                </button>
              ))}
            </div>
          </div>
        )}

        {isLive && (
          <div className="sidebar-section">
            <h2>Session</h2>
            <div className="banner">
              Demo mode keeps the book open 24/7 (
              <span className="mono">ASE_SESSION=always_open</span>
              ). Set <span className="mono">nyse</span> for the America/New_York calendar.
            </div>
          </div>
        )}

        <div className="sidebar-foot">
          Public observation only — no company internals or true FV.
          API on <span className="mono">:8000</span>, UI on <span className="mono">:5173</span>.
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
            <div className="status-row" style={{ marginTop: 10 }}>
              <span className={`pill ${halted ? 'pill-halt' : 'pill-open'}`}>
                {halted
                  ? 'HALTED'
                  : phase === 'continuous'
                    ? isLive
                      ? 'LIVE OPEN'
                      : 'MARKET OPEN'
                    : String(phase).replaceAll('_', ' ').toUpperCase()}
              </span>
              {stress > 1.05 && (
                <span className="pill pill-warn">LIQUIDITY STRESS {stress.toFixed(2)}x</span>
              )}
              {isLive && live.status && (
                <span className="pill mono">
                  seed {live.status.seed} · seq {tick} · trades {live.status.trade_count ?? 0}
                </span>
              )}
              {!isLive && replay.meta && (
                <span className="pill mono">
                  seed {replay.meta.seed} · {replay.meta.days}d · {tickToLabel(tick)}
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

        {(error || (!isLive && !replay.runId && !replay.loadingRuns)) && (
          <div className={`banner ${error ? 'error' : ''}`}>
            {error || 'Select a recorded run to begin.'}
          </div>
        )}

        <section className="workspace">
          <div className="panel chart-panel">
            <div className="panel-header">
              <span>{symbol || '—'} · Mid</span>
              <span className="mono">
                {book?.time_label || (isLive ? 'live' : tickToLabel(tick))}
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
                <span>Agent radar</span>
                <span>by fill count</span>
              </div>
              <div className="panel-body">
                <AgentRadar strategies={strategies} />
              </div>
            </div>
          </div>
        </section>

        {!isLive && (
          <Scrubber
            tick={tick}
            minTick={replay.minTick}
            maxTick={replay.maxTick}
            playing={replay.playing}
            speed={replay.speed}
            speeds={replay.speeds}
            onSeek={(t) => {
              replay.setPlaying(false)
              replay.seekTo(t)
            }}
            onTogglePlay={() => replay.setPlaying((p) => !p)}
            onSpeed={replay.setSpeed}
            busy={busy}
          />
        )}
      </main>
    </div>
  )
}
