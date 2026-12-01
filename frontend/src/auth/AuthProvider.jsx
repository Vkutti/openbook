import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { getAuthMode, getMe, getMyPortfolio, login as apiLogin, logout as apiLogout } from '../api/client'
import { supabase, supabaseConfigured } from '../lib/supabase'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [portfolio, setPortfolio] = useState(null)
  const [loading, setLoading] = useState(true)
  const [mode, setMode] = useState(supabaseConfigured ? 'supabase' : 'file')

  const refresh = useCallback(async () => {
    try {
      const me = await getMe()
      setUser(me.user || null)
      try {
        const pf = await getMyPortfolio()
        setPortfolio(pf)
      } catch {
        setPortfolio(null)
      }
    } catch {
      setUser(null)
      setPortfolio(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    getAuthMode()
      .then((m) => {
        if (m?.mode) setMode(m.mode)
      })
      .catch(() => {})
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  useEffect(() => {
    if (!supabase) return undefined
    const { data: sub } = supabase.auth.onAuthStateChange(() => {
      refresh()
    })
    return () => sub.subscription.unsubscribe()
  }, [refresh])

  const login = useCallback(
    async (identifier, password) => {
      if (mode === 'supabase' && supabase) {
        const email = identifier.includes('@') ? identifier : `${identifier}@users.local`
        const { data, error } = await supabase.auth.signInWithPassword({ email, password })
        if (error) throw new Error(error.message)
        await refresh()
        return { ok: true, user: data.user }
      }
      const res = await apiLogin(identifier, password)
      setUser(res.user)
      await refresh()
      return res
    },
    [mode, refresh],
  )

  const register = useCallback(
    async (email, password, username) => {
      if (!supabase) throw new Error('Supabase is not configured')
      const { data, error } = await supabase.auth.signUp({
        email,
        password,
        options: { data: { username: (username || email.split('@')[0]).toLowerCase() } },
      })
      if (error) throw new Error(error.message)
      await refresh()
      return data
    },
    [refresh],
  )

  const logout = useCallback(async () => {
    if (supabase) {
      await supabase.auth.signOut()
    }
    try {
      await apiLogout()
    } catch {
      /* ignore */
    }
    setUser(null)
    setPortfolio(null)
  }, [])

  const value = useMemo(
    () => ({ user, portfolio, loading, mode, login, register, logout, refresh }),
    [user, portfolio, loading, mode, login, register, logout, refresh],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth requires AuthProvider')
  return ctx
}
