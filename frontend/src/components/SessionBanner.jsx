export default function SessionBanner({
  isOpen,
  phase,
  countdown,
  nextOpen,
  sessionMode,
  isReplay = false,
}) {
  if (isReplay) {
    return (
      <div className="session-banner replay" role="status">
        <div className="session-banner-title">Session replay</div>
        <div className="session-banner-sub">
          Replaying the most recent simulated session — not live. Use the scrubber to seek.
        </div>
      </div>
    )
  }

  if (isOpen) {
    return (
      <div className="session-banner open" role="status">
        <div className="session-banner-title">Market open · {String(phase).replaceAll('_', ' ')}</div>
        <div className="session-banner-sub">
          Live simulated session{sessionMode === 'always_open' ? ' (always_open demo)' : ' · America/New_York'}
        </div>
      </div>
    )
  }

  const when = nextOpen
    ? new Date(nextOpen).toLocaleString('en-US', {
        timeZone: 'America/New_York',
        weekday: 'short',
        month: 'short',
        day: 'numeric',
        hour: 'numeric',
        minute: '2-digit',
        timeZoneName: 'short',
      })
    : 'next NYSE open'

  return (
    <div className="session-banner closed" role="status">
      <div className="session-banner-title">Market closed · opens 9:30 ET</div>
      <div className="session-banner-countdown mono">{countdown}</div>
      <div className="session-banner-sub">Next open {when}</div>
    </div>
  )
}
