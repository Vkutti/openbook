import { Menu, PanelLeftClose, PanelLeftOpen, Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import StatusPill from '../components/ui/StatusPill'
import ThemeSelect from '../components/ui/ThemeSelect'

export default function TopNav({
  title,
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onToggleMobile,
  symbols = [],
  session,
  connected,
}) {
  const navigate = useNavigate()
  const [query, setQuery] = useState('')

  const matches = useMemo(() => {
    const q = query.trim().toUpperCase()
    if (!q) return []
    return symbols.filter((s) => s.includes(q)).slice(0, 8)
  }, [query, symbols])

  const sessionTone = session?.is_open ? 'open' : 'closed'
  const sessionLabel = session?.is_open
    ? `Open · ${String(session.phase || 'continuous').replaceAll('_', ' ')}`
    : 'Closed'

  return (
    <header className="ob-topnav">
      <div className="ob-topnav-left">
        <button
          type="button"
          className="ob-collapse-btn ob-collapse-desktop"
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          onClick={onToggleCollapse}
        >
          {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
        </button>
        <button
          type="button"
          className="ob-collapse-btn ob-collapse-mobile"
          aria-label={mobileOpen ? 'Close menu' : 'Open menu'}
          onClick={onToggleMobile}
        >
          <Menu size={16} />
        </button>
        <h1 className="ob-page-title">{title}</h1>
      </div>

      <div className="ob-topnav-center">
        <div className="ob-search" role="search">
          <Search size={15} strokeWidth={1.75} aria-hidden />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && matches[0]) {
                navigate(`/terminal?symbol=${matches[0]}`)
                setQuery('')
              }
            }}
            placeholder="Search instruments…"
            aria-label="Search instruments"
          />
        </div>
        {matches.length > 0 && (
          <div className="ob-search-results" role="listbox">
            {matches.map((s) => (
              <button
                key={s}
                type="button"
                className="ob-search-result mono"
                onClick={() => {
                  navigate(`/terminal?symbol=${s}`)
                  setQuery('')
                }}
              >
                {s}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="ob-topnav-right">
        <StatusPill tone={connected ? 'live' : 'offline'} pulse={connected}>
          {connected ? 'Connected' : 'Offline'}
        </StatusPill>
        <StatusPill tone={sessionTone}>{sessionLabel}</StatusPill>
        <ThemeSelect />
      </div>
    </header>
  )
}
