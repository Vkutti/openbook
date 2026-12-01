import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useLive } from '../hooks/useLive'
import { useSession } from '../hooks/useSession'
import { useDayReplay } from '../hooks/useDayReplay'
import { useArchive } from '../hooks/useArchive'
import PriceChart from '../components/PriceChart'
import OrderBook from '../components/OrderBook'
import Tape from '../components/Tape'
import Headlines from '../components/Headlines'
import AgentRadar from '../components/AgentRadar'
import OrderTicket from '../components/OrderTicket'
import Scrubber from '../components/Scrubber'
import DaySummaryCard from '../components/DaySummaryCard'
import { getLiveEconomy } from '../api/client'
import { useMyPortfolio } from '../hooks/useMyPortfolio'
import { fmtPct, fmtPrice, tickToLabel } from '../lib/format'
import '../styles/terminal.css'

export default function Terminal() {
  const [searchParams] = useSearchParams()
  const preferred = searchParams.get('symbol')
  const [mode, setMode] = useState('live')
  const [economy, setEconomy] = useState(null)
  const session = useSession()
  const live = useLive(mode === 'live' && session.isOpen)
  const archive = useArchive(mode === 'archive')
  const mine = useMyPortfolio(3000)

  useEffect(() => {
    let cancelled = false
    async function refreshEconomy() {
      try {
        const res = await getLiveEconomy()
        if (!cancelled) setEconomy(res?.economy || null)
      } catch {
        if (!cancelled) setEconomy(null)
      }
    }
    refreshEconomy()
    const id = setInterval(refreshEconomy, 15000)
    return () => {
      cancelled = true
      clearInterval(id)
    }
  }, [])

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

  useEffect(() => {
    if (preferred && desk.symbols?.includes(preferred) && desk.symbol !== preferred) {
      desk.setSymbol?.(preferred)
    }
  }, [preferred, desk.symbols, desk.symbol, desk.setSymbol])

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
  const busy = afterHours ? dayReplay.busy : isArchive ? archive.active.busy : false
  const phase = afterHours
    ? 'closed'
    : isArchive
      ? book?.session_phase || 'continuous'
      : live.phase || session.phase
  const halted = Boolean(book?.halted)
  const stress = book?.liquidity_stress ?? 1
  const summary = afterHours ? dayReplay.summary || session.latestSummary : session.latestSummary
  const showScrubber = afterHours || isArchive
  const scrub = afterHours ? dayReplay : isArchive ? archive.active : null

  return (
    <div className="terminal-page">
      <div className="terminal-toolbar">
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
          </div>
        )}
        {isArchive && (
          <button type="button" className="btn btn-ghost" onClick={archive.refresh}>
            Refresh archives
          </button>
        )}
      </div>

      {isArchive && (
        <div className="terminal-archives run-list">
          {archive.loading && <div className="muted">Loading…</div>}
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
      )}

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
              className={`pill ${halted ? 'pill-halt' : afterHours ? 'pill-closed' : 'pill-open'}`}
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
            {economy?.regime_label && (
              <span className="pill mono">
                {String(economy.regime_label).replaceAll('_', ' ')}
                {economy.flow_multiplier != null ? ` · flow ${Number(economy.flow_multiplier).toFixed(2)}x` : ''}
              </span>
            )}
            {isLiveOpen && (
              <span className="pill mono">
                seq {tick} · {session.sessionMode}
              </span>
            )}
            {busy && <span className="pill muted">Syncing</span>}
          </div>
        </div>
        <div className="quote-block mono">
          <div className="last">{fmtPrice(lastPrice)}</div>
          <div className={`chg ${change == null ? 'muted' : change >= 0 ? 'bull' : 'bear'}`}>
            {fmtPct(change)}
          </div>
        </div>
      </header>

      {error && !snapshot && <div className="banner error">{error}</div>}

      <section className="workspace">
        <div className="panel chart-panel">
          <div className="panel-header">
            <span>{symbol || '—'} · Mid</span>
            <span className="mono">{book?.time_label || (isLiveOpen ? 'live' : tickToLabel(tick))}</span>
          </div>
          <div className="panel-body" style={{ padding: 0 }}>
            <PriceChart
              series={series}
              tick={tick}
              auctions={series?.auctions}
              halts={series?.halts}
            />
          </div>
        </div>

        <div className="panel book-panel">
          <div className="panel-header">
            <span>Order Book</span>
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
            <span>Time & Sales</span>
            <span>{snapshot?.tape?.length || 0} recent</span>
          </div>
          <div className="panel-body">
            <Tape tape={snapshot?.tape || []} symbol={symbol} />
          </div>
        </div>

        <div className="side-stack">
          <div className="panel">
            <div className="panel-header">
              <span>Paper Ticket</span>
            </div>
            <div className="panel-body" key={symbol}>
              <OrderTicket
                symbol={symbol}
                book={book}
                portfolio={mine.data}
                onSubmitted={() => mine.refresh()}
                disabled={afterHours || isArchive}
                disabledReason={
                  afterHours || isArchive
                    ? 'Paper trading is disabled during replay / archive.'
                    : null
                }
              />
            </div>
          </div>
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
              <span>{afterHours ? 'Day Summary' : 'Agent Radar'}</span>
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
    </div>
  )
}
