import { useState } from 'react'
import { useAuth } from '../auth/AuthProvider'
import Panel from '../components/ui/Panel'
import StatusPill from '../components/ui/StatusPill'
import { fmtNotional } from '../lib/format'
import { supabaseConfigured } from '../lib/supabase'

export default function Settings() {
  const { user, portfolio, login, register, logout, loading, mode } = useAuth()
  const [email, setEmail] = useState('')
  const [username, setUsername] = useState('trader')
  const [password, setPassword] = useState('')
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const [tab, setTab] = useState('signin')

  const useSupabase = mode === 'supabase' || supabaseConfigured

  async function onSubmit(e) {
    e.preventDefault()
    setBusy(true)
    setErr(null)
    try {
      if (useSupabase && tab === 'register') {
        await register(email, password, username)
      } else if (useSupabase) {
        await login(email || username, password)
      } else {
        await login(username, password)
      }
    } catch (ex) {
      setErr(ex.message || 'Login failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="ob-settings-page">
      <div className="ob-page-header">
        <h1 className="ob-overview-title">Settings</h1>
      </div>

      <Panel title="Account">
        {loading ? (
          <div className="muted">Checking Session…</div>
        ) : user ? (
          <div className="ob-settings-account">
            <div className="ob-settings-identity">
              <StatusPill tone="live" pulse>
                Signed in
              </StatusPill>
              <span className="mono">{user.username || user.email}</span>
              <span className="muted mono">{user.user_id}</span>
            </div>
            {portfolio?.equity && (
              <div className="mono" style={{ fontSize: 13 }}>
                Paper MTM {fmtNotional(portfolio.equity.mtm)} · Cash{' '}
                {fmtNotional(portfolio.equity.cash)} · Securities{' '}
                {fmtNotional(portfolio.equity.securities_value)}
              </div>
            )}
            <button type="button" className="ob-ticket-submit" onClick={() => logout()} style={{ maxWidth: 200 }}>
              Sign Out
            </button>
          </div>
        ) : (
          <form onSubmit={onSubmit} className="ob-settings-form">
            {useSupabase && (
              <div className="ob-tf-group" role="group" aria-label="Auth mode">
                <button type="button" className={tab === 'signin' ? 'active' : ''} onClick={() => setTab('signin')}>
                  Sign in
                </button>
                <button type="button" className={tab === 'register' ? 'active' : ''} onClick={() => setTab('register')}>
                  Register
                </button>
              </div>
            )}
            {useSupabase ? (
              <>
                <label className="ob-ticket-field">
                  Email
                  <input
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    autoComplete="email"
                    required
                  />
                </label>
                {tab === 'register' && (
                  <label className="ob-ticket-field">
                    Display name
                    <input
                      value={username}
                      onChange={(e) => setUsername(e.target.value)}
                      autoComplete="username"
                    />
                  </label>
                )}
              </>
            ) : (
              <label className="ob-ticket-field">
                Username
                <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" />
              </label>
            )}
            <label className="ob-ticket-field">
              Password
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete={tab === 'register' ? 'new-password' : 'current-password'}
                required
              />
            </label>
            {err && <div className="bear">{err}</div>}
            <button type="submit" className="ob-ticket-submit" disabled={busy}>
              {busy ? 'Working…' : useSupabase && tab === 'register' ? 'Create account' : 'Sign in'}
            </button>
            {!supabaseConfigured && mode !== 'supabase' && (
              <div className="muted" style={{ fontSize: 12 }}>
                Local file auth. Set VITE_SUPABASE_URL + VITE_SUPABASE_PUBLISHABLE_KEY for Supabase.
              </div>
            )}
          </form>
        )}
      </Panel>
    </div>
  )
}
