import { fmtInt, fmtNotional, fmtPct, fmtPrice } from '../../lib/format'

function formatValue(value, format) {
  if (value == null) return '—'
  if (format === 'price') return fmtPrice(value)
  if (format === 'pct') return fmtPct(value)
  if (format === 'notional') return fmtNotional(value)
  if (format === 'int') return fmtInt(value)
  return String(value)
}

export default function Metric({ label, value, format = 'int', hint, delta, deltaFormat = 'pct' }) {
  const deltaClass =
    delta == null ? 'muted' : delta >= 0 ? 'bull' : 'bear'
  return (
    <div className="ob-metric">
      <div className="ob-metric-label">{label}</div>
      <div className="ob-metric-value mono">{formatValue(value, format)}</div>
      <div className="ob-metric-foot">
        {delta != null && (
          <span className={`mono ${deltaClass}`}>
            {delta >= 0 ? '+' : ''}
            {formatValue(delta, deltaFormat)}
          </span>
        )}
        {hint && <span className="muted">{hint}</span>}
      </div>
    </div>
  )
}
