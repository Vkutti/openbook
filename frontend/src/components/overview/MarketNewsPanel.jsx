import { Link } from 'react-router-dom'
import EmptyState from '../ui/EmptyState'
import { tickToLabel } from '../../lib/format'

const FILTERS = [
  ['all', 'All'],
  ['news', 'News'],
  ['economic', 'Economic'],
  ['politics', 'Politics'],
  ['social', 'Social'],
  ['sector', 'Sector'],
  ['competition', 'Competition'],
]

function sourceTone(source) {
  if (source === 'economic') return 'econ'
  if (source === 'politics') return 'politics'
  if (source === 'news') return 'news'
  if (source === 'social') return 'social'
  return 'other'
}

export default function MarketNewsPanel({
  headlines = [],
  economy = null,
  filter = 'all',
  onFilterChange,
}) {
  const rows = headlines.filter((h) => {
    if (filter === 'all') return true
    return (h.source || h.kind || '').toLowerCase() === filter
  })

  return (
    <div className="ob-news">
      {economy ? (
        <div className="ob-macro-strip" aria-label="Macro regime">
          <div>
            <div className="ob-macro-label">Regime</div>
            <div className="ob-macro-value">{economy.regime_label || '—'}</div>
          </div>
          <div>
            <div className="ob-macro-label">Flow</div>
            <div className="ob-macro-value mono">
              {economy.flow_multiplier != null ? Number(economy.flow_multiplier).toFixed(2) : '—'}×
            </div>
          </div>
          <div>
            <div className="ob-macro-label">Inflation</div>
            <div className="ob-macro-value mono">
              {economy.inflation != null ? `${(economy.inflation * 100).toFixed(1)}%` : '—'}
            </div>
          </div>
          <div>
            <div className="ob-macro-label">Policy</div>
            <div className="ob-macro-value mono">
              {economy.policy_stance != null
                ? `${economy.policy_stance > 0 ? '+' : ''}${Number(economy.policy_stance).toFixed(2)}`
                : '—'}
            </div>
          </div>
        </div>
      ) : null}

      <div className="ob-news-filters" role="tablist" aria-label="Headline sources">
        {FILTERS.map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={filter === id}
            className={`ob-news-filter${filter === id ? ' active' : ''}`}
            onClick={() => onFilterChange?.(id)}
          >
            {label}
          </button>
        ))}
      </div>

      {!rows.length ? (
        <EmptyState
          title="No Headlines Yet"
          detail="News, politics, and macro prints land as the live desk runs."
        />
      ) : (
        <ul className="ob-news-list">
          {rows.map((h, i) => {
            const source = (h.source || h.kind || 'headline').toLowerCase()
            return (
              <li key={`${h.tick}-${source}-${i}`} className="ob-news-item">
                <div className="ob-news-meta">
                  <span className={`ob-news-source is-${sourceTone(source)}`}>{source}</span>
                  {h.symbol ? (
                    <Link className="ticker" to={`/?symbol=${h.symbol}`}>
                      {h.symbol}
                    </Link>
                  ) : h.sector ? (
                    <span className="muted">{h.sector}</span>
                  ) : null}
                  <span className="mono muted">{tickToLabel(h.tick)}</span>
                </div>
                <p className="ob-news-text">
                  <span
                    className={
                      h.sign > 0 ? 'bull' : h.sign < 0 ? 'bear' : 'muted'
                    }
                    aria-hidden
                  >
                    {h.sign > 0 ? '▲ ' : h.sign < 0 ? '▼ ' : '● '}
                  </span>
                  {h.headline}
                </p>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
