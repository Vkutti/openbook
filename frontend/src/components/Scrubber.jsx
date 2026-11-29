import { tickToLabel } from '../lib/format'

export default function Scrubber({
  tick,
  minTick,
  maxTick,
  playing,
  speed,
  speeds,
  onSeek,
  onTogglePlay,
  onSpeed,
  busy,
}) {
  const progress =
    maxTick > minTick ? ((tick - minTick) / (maxTick - minTick)) * 100 : 0

  return (
    <div className="scrubber">
      <div className="scrubber-controls">
        <button
          type="button"
          className="btn btn-primary btn-icon"
          onClick={onTogglePlay}
          aria-label={playing ? 'Pause' : 'Play'}
          title={playing ? 'Pause' : 'Play'}
        >
          {playing ? '❚❚' : '▶'}
        </button>
        <button
          type="button"
          className="btn btn-ghost"
          onClick={() => onSeek(minTick)}
          disabled={busy}
        >
          Reset
        </button>
        <div className="speed-group">
          {speeds.map((s) => (
            <button
              key={s}
              type="button"
              className={`btn btn-ghost speed-btn ${speed === s ? 'active' : ''}`}
              onClick={() => onSpeed(s)}
            >
              {s}x
            </button>
          ))}
        </div>
        <div className="scrubber-time mono">
          <strong>{tickToLabel(tick)}</strong>
          <span className="muted">
            tick {tick} / {maxTick}
          </span>
        </div>
      </div>
      <div className="scrubber-track">
        <input
          type="range"
          min={minTick}
          max={Math.max(minTick, maxTick)}
          value={tick}
          onChange={(e) => onSeek(Number(e.target.value))}
          aria-label="Scrub timeline"
        />
        <div className="scrubber-fill" style={{ width: `${progress}%` }} />
      </div>
    </div>
  )
}
