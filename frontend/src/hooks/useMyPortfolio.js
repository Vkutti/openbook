import { useCallback, useEffect, useState } from 'react'
import { getMyOrders, getMyPortfolio } from '../api/client'
import { useAuth } from '../auth/AuthProvider'

export function useMyPortfolio(pollMs = 3000) {
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [orders, setOrders] = useState({ open_orders: [], inbound: [] })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [updatedAt, setUpdatedAt] = useState(null)

  const refresh = useCallback(async () => {
    if (!user) {
      setData(null)
      setOrders({ open_orders: [], inbound: [] })
      setLoading(false)
      setError(null)
      return null
    }
    try {
      const [pf, ord] = await Promise.all([
        getMyPortfolio(),
        getMyOrders().catch(() => ({ open_orders: [], inbound: [] })),
      ])
      setData(pf)
      setOrders({
        open_orders: ord.open_orders || pf.open_orders || [],
        inbound: ord.inbound || [],
      })
      setError(null)
      setUpdatedAt(new Date())
      return pf
    } catch (err) {
      setError(err.message || 'Failed to load paper portfolio')
      return null
    } finally {
      setLoading(false)
    }
  }, [user])

  useEffect(() => {
    let cancelled = false
    async function tick() {
      if (cancelled) return
      await refresh()
    }
    tick()
    if (!user || !pollMs) return undefined
    const id = setInterval(tick, pollMs)
    return () => {
      cancelled = true
      clearInterval(id)
    }
  }, [user, pollMs, refresh])

  return {
    user,
    data,
    equity: data?.equity || {},
    holdings: data?.holdings || [],
    fills: data?.fills || [],
    openOrders: orders.open_orders || [],
    inbound: orders.inbound || [],
    loading,
    error,
    updatedAt,
    refresh,
  }
}
