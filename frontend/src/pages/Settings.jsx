import { useState } from 'react'
import { useAuth } from '../auth/AuthProvider'
import Panel from '../components/ui/Panel'
import StatusPill from '../components/ui/StatusPill'
import { fmtNotional } from '../lib/format'

export default function Settings() {
  const { user, portfolio, login, logout, loading } = useAuth()
  const [username, setUsername] = useState('trader')
  const [password, setPassword] = useState('paper')
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)

  async function onLogin(e) {
    e.preventDefault()
    setBusy(true)
    setErr(null)
    try {
      await login(username, password)
    } catch (ex) {
      setErr(ex.message || 'Login failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="ob-settings-page" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div>
        <div className="ob-overview-kicker">OpenBook · session</div>
        <h1 className="ob-overview-title">Settings</h1>
        <div className="ob-overview-sub">
          Local paper-trading auth. First login creates an account with $100k buying power.
        </div>
      </div>

      <Panel title="Account">
        {loading ? (
          <div className="muted">Checking session…</div>
        ) : user ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <StatusPill tone="live">Signed in</StatusPill>
              <span className="mono">{user.username}</span>
              <span className="muted mono">{user.user_id}</span>
            </div>
            {portfolio?.equity && (
              <div className="mono" style={{ fontSize: 13 }}>
                Paper MTM {fmtNotional(portfolio.equity.mtm)} · Cash{' '}
                {fmtNotional(portfolio.equity.cash)} · Securities{' '}
                {fmtNotional(portfolio.equity.securities_value)}
              </div>
            )}
            <button type="button" className="ob-ticket-submit" onClick={() => logout()}>
              Sign out
            </button>
          </div>
        ) : (
          <form onSubmit={onLogin} style={{ display: 'flex', flexDirection: 'column', gap: 10, maxWidth: 360 }}>
            <label className="ob-ticket-field">
              Username
              <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" />
            </label>
            <label className="ob-ticket-field">
              Password
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
              />
            </label>
            {err && <div className="bear">{err}</div>}
            <button type="submit" className="ob-ticket-submit" disabled={busy}>
              {busy ? 'Signing in…' : 'Sign in / register'}
            </button>
          </form>
        )}
      </Panel>
    </div>
  )
}
