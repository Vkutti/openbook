import { useCallback, useEffect, useState } from 'react'
import { getSession } from '../api/client'

function formatCountdown(ms) {
  if (ms == null || ms <= 0) return '00:00:00'
  const total = Math.floor(ms / 1000)
  const days = Math.floor(total / 86400)
  const hours = Math.floor((total % 86400) / 3600)
  const mins = Math.floor((total % 3600) / 60)
  const secs = total % 60
  const hms = [hours, mins, secs].map((n) => String(n).padStart(2, '0')).join(':')
  return days > 0 ? `${days}d ${hms}` : hms
}

export function useSession(pollMs = 15000) {
  const [session, setSession] = useState(null)
  const [error, setError] = useState(null)
  const [nowMs, setNowMs] = useState(() => Date.now())

  const refresh = useCallback(async () => {
    try {
      const data = await getSession()
      setSession(data)
      setError(null)
    } catch (err) {
      setError(err.message || 'Session unavailable')
    }
  }, [])

  useEffect(() => {
    refresh()
    const id = setInterval(refresh, pollMs)
    return () => clearInterval(id)
  }, [refresh, pollMs])

  useEffect(() => {
    const id = setInterval(() => setNowMs(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])

  const nextOpenMs = session?.next_open ? Date.parse(session.next_open) : null
  const remainingMs =
    nextOpenMs != null && !Number.isNaN(nextOpenMs) ? Math.max(0, nextOpenMs - nowMs) : null

  const isOpen = Boolean(session?.is_open)
  const isClosed = session != null && !isOpen

  return {
    session,
    error,
    refresh,
    isOpen,
    isClosed,
    phase: session?.phase || 'closed',
    sessionMode: session?.session_mode || 'nyse',
    nextOpen: session?.next_open || null,
    countdown: formatCountdown(remainingMs),
    remainingMs,
    latestDay: session?.latest_day || null,
    latestSummary: session?.latest_summary || null,
    label: session?.label || 'Simulated exchange — not a real market',
  }
}
