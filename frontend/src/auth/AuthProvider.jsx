import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import {
  getAuthMode,
  getMe,
  getMyPortfolio,
  login as apiLogin,
  logout as apiLogout,
  patchMe,
} from '../api/client'
import { supabase, supabaseConfigured } from '../lib/supabase'

const AuthContext = createContext(null)

function friendlyAuthError(err, fallback = 'Authentication failed') {
  const msg = String(err?.message || err || fallback)
  const lower = msg.toLowerCase()
  if (lower.includes('email not confirmed') || lower.includes('confirm')) {
    return 'Confirm your email, then sign in again.'
  }
  if (lower.includes('invalid login') || lower.includes('invalid credentials')) {
    return 'Invalid email or password.'
  }
  if (lower.includes('not authenticated') || lower.includes('401')) {
    return 'Session could not be verified by the API. Check Supabase JWT / Auth config.'
  }
  if (lower.includes('paper store') || lower.includes('503')) {
    return 'Signed in, but the paper account database is unavailable.'
  }
  if (lower.includes('api unreachable')) {
    return msg
  }
  return msg || fallback
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [portfolio, setPortfolio] = useState(null)
  const [loading, setLoading] = useState(true)
  const [mode, setMode] = useState(supabaseConfigured ? 'supabase' : 'file')
  const [modeReady, setModeReady] = useState(false)
  const [authError, setAuthError] = useState(null)
  const bootstrapped = useRef(false)
  const refreshInFlight = useRef(null)

  const loadPortfolio = useCallback(async () => {
    try {
      const pf = await getMyPortfolio()
      setPortfolio(pf)
      return pf
    } catch {
      setPortfolio(null)
      return null
    }
  }, [])

  const refresh = useCallback(async ({ withPortfolio = true, awaitPortfolio = false } = {}) => {
    if (refreshInFlight.current) return refreshInFlight.current
    const run = (async () => {
      try {
        const me = await getMe()
        setUser(me.user || null)
        setAuthError(null)
        setLoading(false)
        if (withPortfolio) {
          if (awaitPortfolio) {
            await loadPortfolio()
          } else {
            // Bootstrap: don't block signed-in chrome on wallet fetch
            void loadPortfolio()
          }
        }
        return me.user || null
      } catch (err) {
        setUser(null)
        setPortfolio(null)
        const msg = String(err?.message || '')
        if (msg && !msg.toLowerCase().includes('not authenticated')) {
          setAuthError(friendlyAuthError(err))
        }
        setLoading(false)
        return null
      } finally {
        refreshInFlight.current = null
      }
    })()
    refreshInFlight.current = run
    return run
  }, [loadPortfolio])

  useEffect(() => {
    getAuthMode()
      .then((m) => {
        if (m?.mode) setMode(m.mode)
      })
      .catch(() => {})
      .finally(() => setModeReady(true))
  }, [])

  // Bootstrap session ASAP — don't wait for /auth/mode.
  useEffect(() => {
    if (bootstrapped.current) return undefined
    bootstrapped.current = true
    refresh({ withPortfolio: true })
    return undefined
  }, [refresh])

  useEffect(() => {
    if (!supabase) return undefined
    const { data: sub } = supabase.auth.onAuthStateChange((event, session) => {
      // INITIAL_SESSION overlaps bootstrap refresh; TOKEN_REFRESHED doesn't need /me again.
      if (event === 'INITIAL_SESSION' || event === 'TOKEN_REFRESHED') {
        return
      }
      if (session?.access_token) {
        refresh({ withPortfolio: true })
      } else {
        setUser(null)
        setPortfolio(null)
        setLoading(false)
      }
    })
    return () => sub.subscription.unsubscribe()
  }, [refresh])

  const login = useCallback(
    async (identifier, password) => {
      setAuthError(null)
      const useSb = (modeReady ? mode : supabaseConfigured ? 'supabase' : mode) === 'supabase' && supabase
      if (useSb) {
        const email = identifier.includes('@') ? identifier : `${identifier}@users.local`
        const { data, error } = await supabase.auth.signInWithPassword({ email, password })
        if (error) {
          const msg = friendlyAuthError(error)
          setAuthError(msg)
          throw new Error(msg)
        }
        if (!data.session) {
          const msg = 'Confirm your email, then sign in again.'
          setAuthError(msg)
          throw new Error(msg)
        }
        const meUser = await refresh({ withPortfolio: true })
        if (!meUser) {
          const msg =
            'Supabase signed you in, but /me failed. Check SUPABASE_URL / API keys on the server.'
          setAuthError(msg)
          throw new Error(msg)
        }
        return { ok: true, user: meUser }
      }
      const res = await apiLogin(identifier, password)
      setUser(res.user)
      await refresh({ withPortfolio: true })
      return res
    },
    [mode, modeReady, refresh],
  )

  const register = useCallback(async (email, password, username) => {
    if (!supabase) throw new Error('Supabase is not configured')
    setAuthError(null)
    const { data, error } = await supabase.auth.signUp({
      email,
      password,
      options: { data: { username: (username || email.split('@')[0]).toLowerCase() } },
    })
    if (error) {
      const msg = friendlyAuthError(error)
      setAuthError(msg)
      throw new Error(msg)
    }
    if (!data.session) {
      return {
        ok: true,
        needsEmailConfirm: true,
        message: 'Account created. Confirm your email, then sign in.',
      }
    }
    const meUser = await refresh({ withPortfolio: true })
    return { ok: true, needsEmailConfirm: false, user: meUser }
  }, [refresh])

  const updateUsername = useCallback(
    async (username) => {
      const res = await patchMe({ username })
      if (supabase && res?.user?.username) {
        try {
          await supabase.auth.updateUser({ data: { username: res.user.username } })
        } catch {
          /* metadata sync best-effort */
        }
      }
      await refresh({ withPortfolio: false })
      return res
    },
    [refresh],
  )

  const changePassword = useCallback(async (password) => {
    if (!supabase) throw new Error('Supabase is not configured')
    const { error } = await supabase.auth.updateUser({ password })
    if (error) throw new Error(friendlyAuthError(error))
    return { ok: true }
  }, [])

  const resetPassword = useCallback(async (email) => {
    if (!supabase) throw new Error('Supabase is not configured')
    const redirectTo = `${window.location.origin}/?account=1`
    const { error } = await supabase.auth.resetPasswordForEmail(email, { redirectTo })
    if (error) throw new Error(friendlyAuthError(error))
    return { ok: true }
  }, [])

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
    setAuthError(null)
  }, [])

  const value = useMemo(
    () => ({
      user,
      portfolio,
      loading,
      mode,
      modeReady,
      authError,
      supabaseConfigured,
      login,
      register,
      logout,
      refresh,
      updateUsername,
      changePassword,
      resetPassword,
    }),
    [
      user,
      portfolio,
      loading,
      mode,
      modeReady,
      authError,
      login,
      register,
      logout,
      refresh,
      updateUsername,
      changePassword,
      resetPassword,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth requires AuthProvider')
  return ctx
}
