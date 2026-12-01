import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { X } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import StatusPill from '../components/ui/StatusPill'
import ThemeSelect from '../components/ui/ThemeSelect'
import { fmtNotional } from '../lib/format'
import { supabaseConfigured } from '../lib/supabase'

const SECTIONS = [
  { id: 'overview', label: 'Overview' },
  { id: 'profile', label: 'Profile' },
  { id: 'security', label: 'Security' },
  { id: 'prefs', label: 'Preferences' },
]

export default function AccountDrawer({ open, onClose }) {
  const {
    user,
    portfolio,
    loading,
    mode,
    authError,
    login,
    register,
    logout,
    updateUsername,
    changePassword,
    resetPassword,
  } = useAuth()
  const [section, setSection] = useState('overview')
  const [tab, setTab] = useState('signin')
  const [email, setEmail] = useState('')
  const [username, setUsername] = useState('trader')
  const [password, setPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [err, setErr] = useState(null)
  const [info, setInfo] = useState(null)
  const [busy, setBusy] = useState(false)

  const useSupabase = mode === 'supabase'

  useEffect(() => {
    if (!open) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  useEffect(() => {
    if (user?.username) setDisplayName(user.username)
    if (user?.email) setEmail(user.email)
  }, [user])

  useEffect(() => {
    if (open) {
      setErr(null)
      setInfo(null)
      setSection(user ? 'overview' : 'overview')
    }
  }, [open, user])

  if (!open) return null

  async function onAuthSubmit(e) {
    e.preventDefault()
    setBusy(true)
    setErr(null)
    setInfo(null)
    try {
      if (useSupabase && tab === 'register') {
        const res = await register(email, password, username)
        if (res?.needsEmailConfirm) {
          setInfo(res.message)
          setTab('signin')
        }
      } else if (useSupabase) {
        await login(email, password)
      } else {
        await login(username, password)
      }
    } catch (ex) {
      setErr(ex.message || 'Login failed')
    } finally {
      setBusy(false)
    }
  }

  async function onSaveUsername(e) {
    e.preventDefault()
    setBusy(true)
    setErr(null)
    setInfo(null)
    try {
      await updateUsername(displayName)
      setInfo('Display name updated.')
    } catch (ex) {
      setErr(ex.message || 'Could not update username')
    } finally {
      setBusy(false)
    }
  }

  async function onChangePassword(e) {
    e.preventDefault()
    setBusy(true)
    setErr(null)
    setInfo(null)
    try {
      await changePassword(newPassword)
      setNewPassword('')
      setInfo('Password updated.')
    } catch (ex) {
      setErr(ex.message || 'Could not change password')
    } finally {
      setBusy(false)
    }
  }

  async function onResetPassword() {
    setBusy(true)
    setErr(null)
    setInfo(null)
    try {
      const target = email || user?.email
      if (!target) throw new Error('Enter your email first')
      await resetPassword(target)
      setInfo('Password reset email sent.')
    } catch (ex) {
      setErr(ex.message || 'Reset failed')
    } finally {
      setBusy(false)
    }
  }

  const initials = (user?.username || user?.email || '?').slice(0, 2).toUpperCase()

  return (
    <div className="ob-account-root" role="presentation">
      <button type="button" className="ob-account-backdrop" aria-label="Close account" onClick={onClose} />
      <aside className="ob-account-drawer" role="dialog" aria-modal="true" aria-label="Account">
        <div className="ob-account-head">
          <div>
            <div className="ob-account-kicker">Account</div>
            <div className="ob-account-title">{user ? user.username || user.email : 'Sign In'}</div>
          </div>
          <button type="button" className="ob-account-close" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        {authError && (
          <div className="ob-banner error" style={{ margin: '0 12px 8px' }}>
            {authError}
          </div>
        )}

        {loading ? (
          <div className="ob-account-body muted">Checking Session…</div>
        ) : !user ? (
          <div className="ob-account-body">
            <form onSubmit={onAuthSubmit} className="ob-settings-form">
              {useSupabase && (
                <div className="ob-tf-group" role="group" aria-label="Auth mode">
                  <button type="button" className={tab === 'signin' ? 'active' : ''} onClick={() => setTab('signin')}>
                    Sign In
                  </button>
                  <button
                    type="button"
                    className={tab === 'register' ? 'active' : ''}
                    onClick={() => setTab('register')}
                  >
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
                      Display Name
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
              {useSupabase && tab === 'signin' && (
                <button type="button" className="ob-account-linkbtn" onClick={onResetPassword} disabled={busy}>
                  Forgot Password?
                </button>
              )}
              {err && <div className="bear">{err}</div>}
              {info && <div className="muted">{info}</div>}
              <button type="submit" className="ob-ticket-submit" disabled={busy}>
                {busy ? 'Working…' : useSupabase && tab === 'register' ? 'Create Account' : 'Sign In'}
              </button>
              {!supabaseConfigured && mode !== 'supabase' && (
                <div className="muted" style={{ fontSize: 12 }}>
                  Local file auth. Set VITE_SUPABASE_URL + VITE_SUPABASE_PUBLISHABLE_KEY for Supabase.
                </div>
              )}
            </form>
          </div>
        ) : (
          <>
            <nav className="ob-account-nav" aria-label="Account sections">
              {SECTIONS.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  className={`ob-account-nav-item${section === s.id ? ' active' : ''}`}
                  onClick={() => {
                    setSection(s.id)
                    setErr(null)
                    setInfo(null)
                  }}
                >
                  {s.label}
                </button>
              ))}
            </nav>
            <div className="ob-account-body">
              {section === 'overview' && (
                <div className="ob-account-stack">
                  <div className="ob-account-identity">
                    <div className="ob-account-avatar" aria-hidden>
                      {initials}
                    </div>
                    <div>
                      <StatusPill tone="live" pulse>
                        Signed In
                      </StatusPill>
                      <div className="mono" style={{ marginTop: 6 }}>
                        {user.username || user.email}
                      </div>
                      <div className="muted mono" style={{ fontSize: 11 }}>
                        {user.email || user.user_id}
                      </div>
                    </div>
                  </div>
                  {portfolio?.equity && (
                    <div className="ob-account-equity mono">
                      <div>
                        MTM <strong>{fmtNotional(portfolio.equity.mtm)}</strong>
                      </div>
                      <div>Cash {fmtNotional(portfolio.equity.cash)}</div>
                      <div>Securities {fmtNotional(portfolio.equity.securities_value)}</div>
                    </div>
                  )}
                  <Link to="/trade" className="ob-account-linkbtn" onClick={onClose}>
                    Open Trade
                  </Link>
                  <Link to="/portfolio" className="ob-account-linkbtn" onClick={onClose}>
                    My Paper Wallet
                  </Link>
                  <Link to="/activity" className="ob-account-linkbtn" onClick={onClose}>
                    View Paper Fills
                  </Link>
                </div>
              )}

              {section === 'profile' && (
                <form onSubmit={onSaveUsername} className="ob-settings-form">
                  <label className="ob-ticket-field">
                    Display Name
                    <input
                      value={displayName}
                      onChange={(e) => setDisplayName(e.target.value)}
                      autoComplete="username"
                      required
                      minLength={2}
                      maxLength={32}
                    />
                  </label>
                  <div className="muted" style={{ fontSize: 12 }}>
                    Email is managed by Supabase Auth{user.email ? `: ${user.email}` : ''}.
                  </div>
                  {err && <div className="bear">{err}</div>}
                  {info && <div className="muted">{info}</div>}
                  <button type="submit" className="ob-ticket-submit" disabled={busy}>
                    {busy ? 'Saving…' : 'Save Display Name'}
                  </button>
                </form>
              )}

              {section === 'security' && (
                <div className="ob-account-stack">
                  {useSupabase ? (
                    <>
                      <form onSubmit={onChangePassword} className="ob-settings-form">
                        <label className="ob-ticket-field">
                          New Password
                          <input
                            type="password"
                            value={newPassword}
                            onChange={(e) => setNewPassword(e.target.value)}
                            autoComplete="new-password"
                            required
                            minLength={6}
                          />
                        </label>
                        <button type="submit" className="ob-ticket-submit" disabled={busy}>
                          {busy ? 'Working…' : 'Update Password'}
                        </button>
                      </form>
                      <button type="button" className="ob-account-linkbtn" onClick={onResetPassword} disabled={busy}>
                        Email Password Reset Link
                      </button>
                    </>
                  ) : (
                    <div className="muted">Password changes require Supabase Auth.</div>
                  )}
                  {err && <div className="bear">{err}</div>}
                  {info && <div className="muted">{info}</div>}
                </div>
              )}

              {section === 'prefs' && (
                <div className="ob-account-stack">
                  <div className="ob-account-pref-row">
                    <span>Theme</span>
                    <ThemeSelect />
                  </div>
                  <div className="muted" style={{ fontSize: 12 }}>
                    Auth Mode: <span className="mono">{mode}</span>
                  </div>
                </div>
              )}
            </div>
            <div className="ob-account-foot">
              <button
                type="button"
                className="ob-ticket-submit"
                onClick={async () => {
                  await logout()
                  onClose()
                }}
              >
                Sign Out
              </button>
            </div>
          </>
        )}
      </aside>
    </div>
  )
}
