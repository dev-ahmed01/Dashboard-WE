import {useEffect, useState} from 'react'
import {LockKeyhole, EyeOff, Eye, ArrowUpRight, ChevronRight, CircleHelp, Check, X} from 'lucide-react'
import BrandLogo from './components/BrandLogo'
import ModuleSidebar from './components/ModuleSidebar'
import LeadsPanel from './components/LeadsPanel'
import ModulesPanel from './components/ModulesPanel'

type Nav = 'Modules' | 'Leads'

let accessToken = sessionStorage.getItem('emlen_access_token') || ''

async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {...(options.headers as Record<string, string> || {})}
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`
  if (options.body && !(options.body instanceof FormData)) headers['Content-Type'] = 'application/json'
  const res = await fetch(path, {...options, headers})
  if (!res.ok) {
    let message = `${options.method || 'GET'} ${path} failed (${res.status})`
    try { const j = await res.json(); if (j.detail) message = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail) } catch { /* no body */ }
    throw new Error(message)
  }
  return res.json()
}

const json = (o: unknown) => JSON.stringify(o)

export default function App() {
  const [user, setUser] = useState<{email: string; role: string} | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const [nav, setNav] = useState<Nav>('Modules')
  const [pickedModule, setPickedModule] = useState('')
  const [sidebarReload, setSidebarReload] = useState(0)

  const [loginIdentifier, setLoginIdentifier] = useState('')
  const [loginPassword, setLoginPassword] = useState('')
  const [showLoginPassword, setShowLoginPassword] = useState(false)

  const [showPassword, setShowPassword] = useState(false)
  const [oldPassword, setOldPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')

  function showError(e: unknown) { setError(e instanceof Error ? e.message : String(e)); setMessage('') }
  function notify(msg: string) { setMessage(msg); setError('') }
  async function action(fn: () => Promise<void>) {
    setBusy(true); setError(''); setMessage('')
    try { await fn() } catch (e) { showError(e) } finally { setBusy(false) }
  }

  useEffect(() => {
    if (!accessToken) return
    api<{email: string; role: string}>('/api/auth/me')
      .then(setUser)
      .catch(() => { accessToken = ''; sessionStorage.removeItem('emlen_access_token') })
  }, [])

  async function login() {
    await action(async () => {
      const result = await api<{access_token: string; user: {email: string; role: string}}>(
        '/api/auth/login', {method: 'POST', body: json({identifier: loginIdentifier, password: loginPassword})})
      accessToken = result.access_token
      sessionStorage.setItem('emlen_access_token', accessToken)
      setUser(result.user)
    })
  }

  function logout() {
    accessToken = ''
    sessionStorage.removeItem('emlen_access_token')
    setUser(null); setNav('Modules'); setPickedModule('')
  }

  async function rotatePassword() {
    await action(async () => {
      await api('/api/auth/change-password', {method: 'POST', body: json({old_password: oldPassword, new_password: newPassword})})
      setOldPassword(''); setNewPassword(''); setShowPassword(false)
      notify('Password changed. Sign in again with your new password.')
    })
  }

  function pickModule(name: string) { setError(''); setMessage(''); setPickedModule(name); setNav('Modules') }
  function navigate(name: Nav) { setError(''); setMessage(''); setNav(name) }

  if (!user) return (
    <div className="login-bg">
      <div className="login-card">
        <div className="login-brand"><BrandLogo variant="dark"/></div>
        <div className="login-intro">
          <div className="login-icon" aria-hidden="true"><LockKeyhole size={24}/></div>
          <h1>Welcome back.</h1>
          <p>Sign in to manage your website modules and leads.</p>
        </div>
        <form className="login-form" onSubmit={e => { e.preventDefault(); login() }}>
          <div className="login-field">
            <label htmlFor="login-identifier">Username or email</label>
            <input id="login-identifier" type="text" name="username" placeholder="Enter username or email"
              autoComplete="username" value={loginIdentifier} onChange={e => setLoginIdentifier(e.target.value)} required autoFocus/>
          </div>
          <div className="login-field">
            <label htmlFor="login-password">Password</label>
            <div className="login-password-wrap">
              <input id="login-password" type={showLoginPassword ? 'text' : 'password'} name="password"
                placeholder="Your password" autoComplete="current-password" value={loginPassword}
                onChange={e => setLoginPassword(e.target.value)} required/>
              <button type="button" className="login-password-toggle"
                aria-label={showLoginPassword ? 'Hide password' : 'Show password'} aria-pressed={showLoginPassword}
                onClick={() => setShowLoginPassword(v => !v)}>{showLoginPassword ? <EyeOff size={18}/> : <Eye size={18}/>}</button>
            </div>
          </div>
          <button className="primary fill login-submit" type="submit" disabled={busy}>
            {busy ? 'Signing in…' : 'Sign in'}{!busy && <ArrowUpRight size={18}/>}
          </button>
        </form>
        {error && <div className="alert error login-error" role="alert">{error}</div>}
      </div>
    </div>
  )

  return <div className="shell category-shell">
    <ModuleSidebar activeModule={pickedModule} activeNav={nav} isAdmin={user.role === 'admin'} api={api}
      onPickModule={pickModule} onNavigate={navigate} onSignOut={logout} reloadKey={sidebarReload}/>
    <main className="main">
      <div className="topbar">
        <div className="breadcrumb">Workspace <ChevronRight size={14}/> <span>{nav}</span></div>
        <div className="topbar-right">
          <button className="password-link" onClick={() => setShowPassword(true)}>Change password</button>
          <span className="role">{user.role}</span>
          <div className="avatar">{user.email[0].toUpperCase()}</div>
        </div>
      </div>
      <div className="content">
        {error && <div className="alert error"><CircleHelp size={16}/>{error}<button onClick={() => setError('')}><X size={16}/></button></div>}
        {message && <div className="alert success"><Check size={16}/>{message}<button onClick={() => setMessage('')}><X size={16}/></button></div>}
        {nav === 'Leads' && <LeadsPanel busy={busy} action={action} api={api} json={json} notify={notify}/>}
        {nav === 'Modules' && <ModulesPanel busy={busy} isAdmin={user.role === 'admin'} action={action} api={api}
          json={json} notify={notify} moduleName={pickedModule} onCountsChanged={() => setSidebarReload(k => k + 1)}/>}
      </div>
    </main>
    {showPassword && <div className="dialog-backdrop"><form className="dialog-card" onSubmit={e => { e.preventDefault(); rotatePassword() }}>
      <h2>Change your password</h2>
      <p>All existing sessions will be signed out after the change.</p>
      <label>Current password<input type="password" value={oldPassword} required onChange={e => setOldPassword(e.target.value)}/></label>
      <label>New password (minimum 12 characters)<input type="password" value={newPassword} minLength={12} required onChange={e => setNewPassword(e.target.value)}/></label>
      <div className="button-group">
        <button type="button" className="outline" onClick={() => setShowPassword(false)}>Cancel</button>
        <button className="primary" disabled={busy}>Change password</button>
      </div>
    </form></div>}
  </div>
}
