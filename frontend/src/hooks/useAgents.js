import { useCallback, useEffect, useMemo, useState } from 'react'
import { getLiveListings, getLiveStrategies, getLiveStatus, getSession } from '../api/client'

export function useAgents(pollMs = 3000) {
  const [strategies, setStrategies] = useState([])
  const [listings, setListings] = useState([])
  const [live, setLive] = useState(null)
  const [session, setSession] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [updatedAt, setUpdatedAt] = useState(null)
  const [sortKey, setSortKey] = useState('trades')
  const [sector, setSector] = useState('ALL')

  const refresh = useCallback(async ({ soft = false } = {}) => {
    if (!soft) setLoading(true)
    try {
      const [strat, list, st, sess] = await Promise.all([
        getLiveStrategies().catch(() => ({ strategies: [] })),
        getLiveListings().catch(() => ({ listings: [] })),
        getLiveStatus().catch(() => null),
        getSession().catch(() => null),
      ])
      setStrategies(strat.strategies || [])
      setListings(list.listings || [])
      setLive(st)
      setSession(sess)
      setError(null)
      setUpdatedAt(new Date())
    } catch (err) {
      setError(err.message || 'Failed to load agent strategies')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    refresh()
    const id = setInterval(() => refresh({ soft: true }), pollMs)
    return () => clearInterval(id)
  }, [refresh, pollMs])

  const ranked = useMemo(() => {
    const totalVol = strategies.reduce((a, s) => a + Number(s.volume || 0), 0)
    const totalNotional = strategies.reduce((a, s) => a + Number(s.notional || 0), 0)
    const rows = strategies.map((s) => {
      const trades = Number(s.trades || 0)
      const buys = Number(s.buys || 0)
      const sells = Number(s.sells || 0)
      const volume = Number(s.volume || 0)
      const notional = Number(s.notional || 0)
      return {
        ...s,
        trades,
        buys,
        sells,
        volume,
        notional,
        buyShare: trades > 0 ? buys / trades : 0,
        sellShare: trades > 0 ? sells / trades : 0,
        volumeShare: totalVol > 0 ? volume / totalVol : 0,
        notionalShare: totalNotional > 0 ? notional / totalNotional : 0,
      }
    })
    const key = sortKey
    rows.sort((a, b) => Number(b[key] || 0) - Number(a[key] || 0))
    return rows.map((r, i) => ({ ...r, rank: i + 1 }))
  }, [strategies, sortKey])

  const sectors = useMemo(() => {
    const set = new Set(listings.map((l) => l.sector).filter(Boolean))
    return ['ALL', ...[...set].sort()]
  }, [listings])

  const sectorListings = useMemo(() => {
    if (sector === 'ALL') return listings
    return listings.filter((l) => l.sector === sector)
  }, [listings, sector])

  const totals = useMemo(() => {
    const trades = ranked.reduce((a, s) => a + s.trades, 0)
    const volume = ranked.reduce((a, s) => a + s.volume, 0)
    const notional = ranked.reduce((a, s) => a + s.notional, 0)
    const buys = ranked.reduce((a, s) => a + s.buys, 0)
    const sells = ranked.reduce((a, s) => a + s.sells, 0)
    return { trades, volume, notional, buys, sells, types: ranked.length }
  }, [ranked])

  return {
    ranked,
    listings: sectorListings,
    sectors,
    sector,
    setSector,
    sortKey,
    setSortKey,
    totals,
    live,
    session,
    error,
    loading,
    updatedAt,
    connected: !error,
    refresh,
  }
}
