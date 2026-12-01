export default function StatusPill({ tone = 'neutral', children, pulse = false }) {
  return (
    <span
      className={`ob-status-pill ob-status-${tone}${pulse ? ' is-pulse' : ''}`}
      data-pulse={pulse ? 'true' : undefined}
    >
      <span className="ob-status-dot" aria-hidden />
      {children}
    </span>
  )
}
