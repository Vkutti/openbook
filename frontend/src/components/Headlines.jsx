import { tickToLabel } from '../lib/format'

export default function Headlines({ headlines = [], symbol }) {
  const rows = [...headlines]
    .reverse()
    .filter((h) => {
      if (!symbol) return true
      if (!h.symbol) return true
      return h.symbol === symbol
    })

  return (
    <div className="headlines">
      {rows.length === 0 && <div className="empty muted">No Headlines</div>}
      {rows.map((h, i) => (
        <article className="headline" key={`${h.tick}-${h.kind}-${i}`}>
          <div className="headline-meta mono">
            <span className={h.sign > 0 ? 'bull' : h.sign < 0 ? 'bear' : 'muted'}>
              {h.sign > 0 ? '▲' : h.sign < 0 ? '▼' : '●'}
            </span>
            <span className="muted">{tickToLabel(h.tick)}</span>
            <span className="tag">{h.source}</span>
            {h.symbol && <span className="tag">{h.symbol}</span>}
          </div>
          <p>{h.headline}</p>
        </article>
      ))}
    </div>
  )
}
