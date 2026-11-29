import { useCallback, useEffect, useState } from 'react'
import { listDays, listRuns } from '../api/client'
import { useDayReplay } from './useDayReplay'
import { useReplay } from './useReplay'

const DAY_ID_RE = /^\d{4}-\d{2}-\d{2}$/

/**
 * Archive browser: batch recorded runs + live session days under one list.
 * Selecting a YYYY-MM-DD id uses day replay; other ids use batch run replay.
 */
export function useArchive(enabled) {
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(false)
  const [listError, setListError] = useState(null)
  const [selectedId, setSelectedId] = useState(null)

  const isDay = selectedId != null && DAY_ID_RE.test(selectedId)
  const replay = useReplay()
  const dayReplay = useDayReplay(enabled && isDay ? selectedId : null, {
    autoPlay: false,
    defaultSpeed: 8,
  })

  const refresh = useCallback(async () => {
    if (!enabled) return
    setLoading(true)
    setListError(null)
    try {
      const [runs, days] = await Promise.all([
        listRuns().catch(() => []),
        listDays().catch(() => []),
      ])
      const dayItems = (days || [])
        .filter((d) => (d.max_tick || 0) > 0 || (d.event_count || 0) > 0)
        .map((d) => ({
          id: d.run_id,
          kind: 'day',
          label: d.run_id,
          meta: `live day · ${d.max_tick ?? 0} ticks`,
          sort: d.trading_date || d.run_id,
          raw: d,
        }))
      const runItems = (runs || []).map((r) => ({
        id: r.run_id,
        kind: 'run',
        label: r.run_id,
        meta: `seed ${r.seed ?? '—'} · ${r.days ?? '—'}d · ${r.event_count ?? 0} ev`,
        sort: r.created_at || r.run_id,
        raw: r,
      }))
      const merged = [...dayItems, ...runItems].sort((a, b) =>
        String(b.sort).localeCompare(String(a.sort)),
      )
      setItems(merged)
      setSelectedId((prev) => {
        if (prev && merged.some((x) => x.id === prev)) return prev
        return merged[0]?.id || null
      })
    } catch (err) {
      setListError(err.message || 'Failed to load archives')
    } finally {
      setLoading(false)
    }
  }, [enabled])

  useEffect(() => {
    if (enabled) refresh()
  }, [enabled, refresh])

  // Drive batch replay selection when a non-day archive is chosen
  useEffect(() => {
    if (!enabled) return
    if (selectedId && !DAY_ID_RE.test(selectedId)) {
      replay.setRunId(selectedId)
    }
  }, [enabled, selectedId]) // eslint-disable-line react-hooks/exhaustive-deps

  const active = isDay ? dayReplay : replay

  return {
    items,
    loading,
    listError,
    refresh,
    selectedId,
    setSelectedId,
    isDay,
    active,
    replay,
    dayReplay,
  }
}
