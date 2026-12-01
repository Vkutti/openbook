import { Menu, Search, UserRound, X } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, NavLink, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthProvider'
import StatusPill from '../components/ui/StatusPill'
import ThemeSelect from '../components/ui/ThemeSelect'
import { NAV_ITEMS } from './nav'

export default function TopNav({
  mobileOpen,
  onToggleMobile,
  symbols = [],
  session,
  connected,
  onOpenAccount,
}) {
  const navigate = useNavigate()
  const { user, loading } = useAuth()
  const [query, setQuery] = useState('')

  const matches = useMemo(() => {
    const q = query.trim().toUpperCase()
    if (!q) return []
    return symbols.filter((s) => s.includes(q)).slice(0, 32)
  }, [query, symbols])

  const sessionTone = session?.is_open ? 'open' : 'closed'
  const sessionLabel = session?.is_open
    ? `Open · ${String(session.phase || 'continuous').replaceAll('_', ' ')}`
    : 'Closed'

  return (
    <header className="ob-topnav">
      <div className="ob-topnav-brand">
        <button
          type="button"
          className="ob-collapse-btn ob-collapse-mobile"
          aria-label={mobileOpen ? 'Close menu' : 'Open menu'}
          onClick={onToggleMobile}
        >
          {mobileOpen ? <X size={16} /> : <Menu size={16} />}
        </button>
        <Link to="/" className="ob-brand-inline" aria-label="OpenBook home">
          <span className="ob-brand-mark" aria-hidden>
            OB
          </span>
          <span className="ob-brand-name">OpenBook</span>
        </Link>
      </div>

      <nav className="ob-nav-horizontal" aria-label="Primary">
        {NAV_ITEMS.map(({ to, label, end }) => (
          <NavLink
            key={to}
            to={to}
            end={Boolean(end)}
            className={({ isActive }) => `ob-nav-link${isActive ? ' active' : ''}`}
          >
            {label}
          </NavLink>
        ))}
      </nav>

      <div className="ob-topnav-center">
        <div className="ob-search ob-search-wide" role="search">
          <Search size={15} strokeWidth={1.75} aria-hidden />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && matches[0]) {
                navigate(`/?symbol=${matches[0]}`)
                setQuery('')
              }
            }}
            placeholder="Search Instruments…"
            aria-label="Search Instruments"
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
                  navigate(`/?symbol=${s}`)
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
          {connected ? 'Live' : 'Offline'}
        </StatusPill>
        <StatusPill tone={sessionTone}>{sessionLabel}</StatusPill>
        <ThemeSelect />
        <button
          type="button"
          className={`ob-account-btn${user ? ' is-signed-in' : ''}`}
          onClick={onOpenAccount}
          aria-label={user ? 'Open Account' : 'Sign In'}
        >
          <UserRound size={15} strokeWidth={1.75} aria-hidden />
          <span>
            {loading ? '…' : user ? (user.username || user.email || 'Account').slice(0, 16) : 'Sign In'}
          </span>
        </button>
      </div>
    </header>
  )
}
