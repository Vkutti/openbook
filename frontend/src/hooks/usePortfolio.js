import { useCallback, useEffect, useMemo, useState } from 'react'
import { getLivePortfolio } from '../api/client'

export function usePortfolio(pollMs = 3000) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [updatedAt, setUpdatedAt] = useState(null)

  const refresh = useCallback(async ({ soft = false } = {}) => {
    if (!soft) setLoading(true)
    try {
      const body = await getLivePortfolio()
      setData(body)
      setError(null)
      setUpdatedAt(new Date())
    } catch (err) {
      setError(err.message || 'Failed to load portfolio')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    refresh()
    const id = setInterval(() => refresh({ soft: true }), pollMs)
    return () => clearInterval(id)
  }, [refresh, pollMs])

  const holdings = useMemo(() => {
    const rows = [...(data?.holdings_by_symbol || [])]
    rows.sort((a, b) => Number(b.market_value || 0) - Number(a.market_value || 0))
    return rows
  }, [data])

  const strategies = useMemo(() => {
    const rows = [...(data?.by_strategy || [])]
    rows.sort((a, b) => Number(b.day_pnl || 0) - Number(a.day_pnl || 0))
    return rows
  }, [data])

  const sectors = data?.sector_breakdown || []
  const curve = data?.equity_curve || []
  const equity = data?.equity || {}

  return {
    data,
    equity,
    holdings,
    strategies,
    sectors,
    curve,
    error,
    loading,
    updatedAt,
    refresh,
  }
}
