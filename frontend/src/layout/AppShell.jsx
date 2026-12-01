import { useEffect, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { getHealth, getLiveStatus, getSession } from '../api/client'
import Sidebar from './Sidebar'
import TopNav from './TopNav'

export default function AppShell() {
  const location = useLocation()
  const [mobileOpen, setMobileOpen] = useState(false)
  const [session, setSession] = useState(null)
  const [connected, setConnected] = useState(false)
  const [symbols, setSymbols] = useState([])

  const isTerminal = location.pathname === '/' || location.pathname.startsWith('/terminal')

  useEffect(() => {
    setMobileOpen(false)
  }, [location.pathname])

  useEffect(() => {
    let cancelled = false

    async function refresh() {
      try {
        const [health, sess, live] = await Promise.all([
          getHealth().catch(() => null),
          getSession().catch(() => null),
          getLiveStatus().catch(() => null),
        ])
        if (cancelled) return
        setConnected(Boolean(health?.ok))
        setSession(sess)
        const syms =
          live?.day?.symbols ||
          live?.symbols ||
          sess?.latest_day?.symbols ||
          []
        setSymbols(syms)
      } catch {
        if (!cancelled) setConnected(false)
      }
    }

    refresh()
    const id = setInterval(refresh, 10000)
    return () => {
      cancelled = true
      clearInterval(id)
    }
  }, [])

  return (
    <div
      className={`ob-shell${mobileOpen ? ' is-mobile-open' : ''}`}
      onClick={(e) => {
        if (mobileOpen && e.target === e.currentTarget) setMobileOpen(false)
      }}
    >
      <TopNav
        mobileOpen={mobileOpen}
        onToggleMobile={() => setMobileOpen((v) => !v)}
        symbols={symbols}
        session={session}
        connected={connected}
      />
      <Sidebar />
      <div className="ob-main">
        <div
          key={location.pathname}
          className={`ob-page ob-page-enter${isTerminal ? ' is-terminal' : ''}`}
        >
          <Outlet context={{ session, connected, symbols }} />
        </div>
      </div>
    </div>
  )
}
