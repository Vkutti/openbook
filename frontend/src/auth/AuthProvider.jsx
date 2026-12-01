import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { getMe, getMyPortfolio, login as apiLogin, logout as apiLogout } from '../api/client'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [portfolio, setPortfolio] = useState(null)
  const [loading, setLoading] = useState(true)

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
    refresh()
  }, [refresh])

  const login = useCallback(async (username, password) => {
    const res = await apiLogin(username, password)
    setUser(res.user)
    await refresh()
    return res
  }, [refresh])

  const logout = useCallback(async () => {
    await apiLogout()
    setUser(null)
    setPortfolio(null)
  }, [])

  const value = useMemo(
    () => ({ user, portfolio, loading, login, logout, refresh }),
    [user, portfolio, loading, login, logout, refresh],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth requires AuthProvider')
  return ctx
}
