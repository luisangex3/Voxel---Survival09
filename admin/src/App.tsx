import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import {
  Activity, AlertCircle, AtSign, Ban, Bell, Check, CheckCircle2, ChevronDown, ChevronLeft, ChevronRight,
  CircleHelp, Clock3, Cloud, Copy, Database, ExternalLink, Eye, FileImage, FileText, Filter,
  Fingerprint, Gauge, HardDrive, KeyRound, LayoutDashboard, LoaderCircle, Lock, LogOut, Mail,
  Menu, MessageSquareText, MoreHorizontal, ArrowUpRight, PanelLeftClose, PanelLeftOpen, RefreshCw, Search,
  Server, Settings2, Shield, ShieldAlert, ShieldCheck, Smartphone, Sparkles, Trash2, Users, X, Zap,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { adminCall, formatBytes, formatDate, initials } from './lib/api'
import { hasSupabaseConfig, supabase } from './lib/supabase'

type Session = Awaited<ReturnType<typeof supabase.auth.getSession>>['data']['session']
type Overview = {
  counts: { users: number; servers: number; members: number; messages: number; reports: number; openReports: number; activeSessions: number }
  database: Record<string, any>
  databaseLatencyMs: number
  clientRttMs: number
  sampledAt: string
  recentActivity: any[]
}
type UserRow = any
type ServerRow = any
type ReportRow = any

type ToastMessage = { id: number; kind: 'success' | 'error' | 'info'; text: string }

const navGroups: Array<{ label: string; items: Array<{ id: string; label: string; icon: LucideIcon }> }> = [
  { label: 'GENERAL', items: [
    { id: 'overview', label: 'Resumen', icon: LayoutDashboard },
    { id: 'users', label: 'Usuarios', icon: Users },
    { id: 'servers', label: 'Servidores', icon: Server },
    { id: 'reports', label: 'Reportes', icon: ShieldAlert },
  ] },
  { label: 'PLATAFORMA', items: [
    { id: 'accounts', label: 'Cuentas y acceso', icon: Fingerprint },
    { id: 'files', label: 'Archivos', icon: FileImage },
    { id: 'database', label: 'Base de datos', icon: Database },
    { id: 'audit', label: 'Auditoría', icon: Activity },
  ] },
]

const pageTitles: Record<string, { title: string; subtitle: string }> = {
  overview: { title: 'Centro de control', subtitle: 'El estado de Duper, de un vistazo.' },
  users: { title: 'Usuarios', subtitle: 'Cuentas, perfiles, sesiones y moderación global.' },
  servers: { title: 'Servidores', subtitle: 'Comunidades, propietarios, canales y miembros.' },
  reports: { title: 'Centro de reportes', subtitle: 'Revisa los avisos enviados desde la aplicación.' },
  accounts: { title: 'Cuentas y acceso', subtitle: 'Identidades vinculadas, correo y métodos de acceso.' },
  files: { title: 'Almacenamiento', subtitle: 'Archivos registrados y consumo del bucket privado.' },
  database: { title: 'Infraestructura', subtitle: 'Métricas medibles de Postgres y Storage.' },
  audit: { title: 'Registro de actividad', subtitle: 'Historial de acciones realizadas desde esta consola.' },
}

function Toasts({ items, dismiss }: { items: ToastMessage[]; dismiss: (id: number) => void }) {
  return <div className="toast-stack" aria-live="polite">
    <AnimatePresence>{items.map(item => <motion.div key={item.id} initial={{ opacity: 0, y: 14, scale: .97 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, x: 30 }} className={`toast toast-${item.kind}`}>
      {item.kind === 'success' ? <CheckCircle2 size={17} /> : item.kind === 'error' ? <AlertCircle size={17} /> : <Bell size={17} />}
      <span>{item.text}</span><button onClick={() => dismiss(item.id)} aria-label="Cerrar aviso"><X size={15} /></button>
    </motion.div>)}</AnimatePresence>
  </div>
}

function Spinner({ label = 'Cargando' }: { label?: string }) {
  return <div className="loading-state"><LoaderCircle className="spin" size={23} /><span>{label}</span></div>
}

function EmptyState({ icon: Icon = CircleHelp, title, text }: { icon?: LucideIcon; title: string; text: string }) {
  return <div className="empty-state"><span className="empty-icon"><Icon size={22} /></span><strong>{title}</strong><span>{text}</span></div>
}

function Avatar({ name, image, size = 'md' }: { name?: string | null; image?: string | null; size?: 'sm' | 'md' | 'lg' }) {
  return <span className={`avatar avatar-${size}`}>{image ? <img src={image} alt="" loading="lazy" /> : initials(name)}</span>
}

function StatusPill({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'success' | 'warning' | 'danger' | 'neutral' | 'info' }) {
  return <span className={`status-pill status-${tone}`}><i />{children}</span>
}

function SectionHeader({ eyebrow, title, text, action }: { eyebrow?: string; title: string; text?: string; action?: ReactNode }) {
  return <div className="section-head"><div>{eyebrow && <div className="eyebrow">{eyebrow}</div>}<h2>{title}</h2>{text && <p>{text}</p>}</div>{action}</div>
}

function LoginScreen({ onLogin }: { onLogin: (email: string, password: string) => Promise<void> }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError('')
    try { await onLogin(email.trim(), password) }
    catch (e) { setError(friendlyError(e)) }
    finally { setBusy(false) }
  }
  return <div className="auth-screen">
    <div className="auth-orb orb-one" /><div className="auth-orb orb-two" />
    <motion.div className="auth-card" initial={{ opacity: 0, y: 22 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: .45 }}>
      <div className="brand-lockup"><div className="brand-mark">D<span>.</span></div><div><b>duper<span>control</span></b><small>OWNER CONSOLE</small></div></div>
      <div className="auth-badge"><ShieldCheck size={14} /> ACCESO PRIVADO</div>
      <h1>Bienvenido de vuelta.</h1><p className="auth-sub">Un espacio seguro para administrar la plataforma Duper.</p>
      <form onSubmit={submit} className="auth-form">
        <label>Correo del propietario</label><div className="field-wrap"><Mail size={17} /><input value={email} onChange={e => setEmail(e.target.value)} type="email" placeholder="owner@duper.app" autoComplete="username" required /></div>
        <label>Contraseña</label><div className="field-wrap"><KeyRound size={17} /><input value={password} onChange={e => setPassword(e.target.value)} type="password" placeholder="Tu contraseña" autoComplete="current-password" required /></div>
        {error && <div className="inline-error"><AlertCircle size={15} />{error}</div>}
        <button className="primary-btn full-btn" type="submit" disabled={busy}>{busy ? <LoaderCircle className="spin" size={17} /> : <Lock size={16} />} Entrar al panel <ChevronRight size={17} /></button>
      </form>
      <div className="auth-foot"><Shield size={14} /> Sin registro público · Acceso mediante lista privada de Dueños</div>
    </motion.div>
    <div className="auth-caption">DUPER CONTROL <span>•</span> SISTEMA DE ADMINISTRACIÓN</div>
  </div>
}

function MfaScreen({ onVerified, onCancel }: { onVerified: () => void; onCancel: () => void }) {
  const [phase, setPhase] = useState<'loading' | 'enroll' | 'challenge'>('loading')
  const [factorId, setFactorId] = useState('')
  const [challengeId, setChallengeId] = useState('')
  const [qrCode, setQrCode] = useState('')
  const [secret, setSecret] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let alive = true
    const prepare = async () => {
      const { data, error: factorError } = await supabase.auth.mfa.listFactors()
      if (factorError) throw factorError
      const verified = data.totp.find((item: any) => item.status === 'verified')
      if (verified) {
        const { data: challenge, error: challengeError } = await supabase.auth.mfa.challenge({ factorId: verified.id })
        if (challengeError) throw challengeError
        if (alive) { setFactorId(verified.id); setChallengeId(challenge.id); setPhase('challenge') }
        return
      }
      const pending = data.all.find((item: any) => item.factor_type === 'totp' && item.status === 'unverified')
      if (pending) {
        const { error: removePendingError } = await supabase.auth.mfa.unenroll({ factorId: pending.id })
        if (removePendingError) throw removePendingError
      }
      const { data: enrolled, error: enrollError } = await supabase.auth.mfa.enroll({ factorType: 'totp', friendlyName: 'Duper Control' })
      if (enrollError) throw enrollError
      const factor: any = enrolled
      const { data: challenge, error: challengeError } = await supabase.auth.mfa.challenge({ factorId: factor.id })
      if (challengeError) throw challengeError
      if (alive) {
        setFactorId(factor.id); setChallengeId(challenge.id)
        setQrCode(factor.totp?.qr_code ?? ''); setSecret(factor.totp?.secret ?? '')
        setPhase('enroll')
      }
    }
    prepare().catch(e => { if (alive) { setError(friendlyError(e)); setPhase('challenge') } })
    return () => { alive = false }
  }, [])

  const verify = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError('')
    try {
      const { error: verifyError } = await supabase.auth.mfa.verify({ factorId, challengeId, code: code.replace(/\s/g, '') })
      if (verifyError) throw verifyError
      const status = await adminCall<any>('status')
      if (status.currentLevel !== 'aal2') throw new Error('MFA_NOT_VERIFIED')
      onVerified()
    } catch (e) { setError(friendlyError(e)) }
    finally { setBusy(false) }
  }
  return <div className="auth-screen"><div className="auth-orb orb-one" /><div className="auth-orb orb-two" />
    <motion.div className="auth-card mfa-card" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}>
      <div className="mfa-icon"><Fingerprint size={27} /></div><div className="auth-badge"><ShieldCheck size={14} /> VERIFICACIÓN ADICIONAL</div>
      <h1>{phase === 'enroll' ? 'Protege tu consola.' : 'Confirma tu identidad.'}</h1>
      <p className="auth-sub">{phase === 'enroll' ? 'Configura una aplicación autenticadora para activar el acceso administrativo.' : 'Introduce el código de 6 dígitos de tu aplicación autenticadora.'}</p>
      {phase === 'loading' ? <Spinner label="Preparando verificación segura…" /> : <>
        {phase === 'enroll' && <div className="totp-setup">
          {qrCode && <img className="totp-qr" src={qrCode.startsWith('data:') ? qrCode : `data:image/svg+xml;utf8,${encodeURIComponent(qrCode)}`} alt="Código QR de autenticación" />}
          {secret && <div className="secret-box"><span>Clave manual</span><code>{secret}</code><button className="icon-btn" onClick={() => navigator.clipboard?.writeText(secret)}><Copy size={15} /></button></div>}
          <p>Escanea el código con Google Authenticator, 1Password o una app TOTP compatible y escribe el código que aparezca.</p>
        </div>}
        <form onSubmit={verify} className="auth-form"><label>Código de verificación</label><div className="field-wrap code-field"><Fingerprint size={17} /><input inputMode="numeric" autoComplete="one-time-code" maxLength={8} value={code} onChange={e => setCode(e.target.value.replace(/[^0-9 ]/g, '').slice(0, 8))} placeholder="000 000" required /></div>
          {error && <div className="inline-error"><AlertCircle size={15} />{error}</div>}
          <button className="primary-btn full-btn" disabled={busy || code.replace(/\s/g, '').length < 6}>{busy ? <LoaderCircle className="spin" size={17} /> : <ShieldCheck size={16} />} Verificar y continuar <ChevronRight size={17} /></button>
        </form>
      </>}
      <button className="text-btn centered" onClick={onCancel}><ChevronLeft size={15} /> Cerrar sesión</button>
    </motion.div>
  </div>
}

function App() {
  const [session, setSession] = useState<Session>(null)
  const [authState, setAuthState] = useState<'loading' | 'login' | 'checking' | 'mfa' | 'ready'>('loading')
  const [ownerEmail, setOwnerEmail] = useState('')
  const [mobileNav, setMobileNav] = useState(false)
  const [collapsed, setCollapsed] = useState(false)
  const [activePage, setActivePage] = useState('overview')
  const [overview, setOverview] = useState<Overview | null>(null)
  const [overviewBusy, setOverviewBusy] = useState(false)
  const [lastRefresh, setLastRefresh] = useState<Date | null>(null)
  const [toasts, setToasts] = useState<ToastMessage[]>([])
  const [refreshKey, setRefreshKey] = useState(0)

  const notify = useCallback((text: string, kind: ToastMessage['kind'] = 'success') => {
    const id = Date.now() + Math.floor(Math.random() * 1000)
    setToasts(prev => [...prev, { id, text, kind }])
    window.setTimeout(() => setToasts(prev => prev.filter(item => item.id !== id)), 4800)
  }, [])

  useEffect(() => {
    if (!hasSupabaseConfig) { setAuthState('login'); return }
    let alive = true
    supabase.auth.getSession().then(({ data }) => {
      if (!alive) return
      setSession(data.session)
      setAuthState(data.session ? 'checking' : 'login')
    })
    const { data: listener } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      setSession(nextSession)
      setAuthState(nextSession ? 'checking' : 'login')
    })
    return () => { alive = false; listener.subscription.unsubscribe() }
  }, [])

  useEffect(() => {
    if (!session) return
    let alive = true
    adminCall<any>('status').then(status => {
      if (!alive) return
      setOwnerEmail(status.actor?.email ?? '')
      setAuthState(status.currentLevel === 'aal2' ? 'ready' : 'mfa')
    }).catch(async error => {
      if (!alive) return
      const message = friendlyError(error)
      await supabase.auth.signOut()
      setSession(null)
      setAuthState('login')
      notify(message, 'error')
    })
    return () => { alive = false }
  }, [session?.access_token, notify])

  const refreshOverview = useCallback(async (silent = false) => {
    if (!silent) setOverviewBusy(true)
    try {
      const data = await adminCall<Overview>('overview')
      setOverview(data); setLastRefresh(new Date())
    } catch (e) { if (!silent) notify(friendlyError(e), 'error') }
    finally { if (!silent) setOverviewBusy(false) }
  }, [notify])

  useEffect(() => {
    if (authState !== 'ready') return
    const refreshIfVisible = () => { if (document.visibilityState === 'visible') refreshOverview(true) }
    refreshIfVisible()
    const timer = window.setInterval(refreshIfVisible, 15000)
    document.addEventListener('visibilitychange', refreshIfVisible)
    return () => { window.clearInterval(timer); document.removeEventListener('visibilitychange', refreshIfVisible) }
  }, [authState, refreshOverview, refreshKey])

  const login = async (email: string, password: string) => {
    const { error } = await supabase.auth.signInWithPassword({ email, password })
    if (error) throw error
  }
  const logout = async () => { await supabase.auth.signOut(); setOverview(null); setAuthState('login') }
  const onVerified = async () => {
    const { data } = await supabase.auth.getSession()
    setSession(data.session)
    setAuthState('ready')
    notify('Verificación completada. Bienvenido a Duper Control.')
  }

  if (!hasSupabaseConfig) return <div className="config-screen"><div className="config-card"><div className="brand-mark">D<span>.</span></div><h2>Falta configurar Supabase</h2><p>Define <code>VITE_SUPABASE_URL</code> y <code>VITE_SUPABASE_ANON_KEY</code> en las variables de entorno del panel y vuelve a compilar.</p></div></div>
  if (authState === 'loading' || authState === 'checking') return <div className="boot-screen"><div className="brand-mark">D<span>.</span></div><Spinner label="Conectando con Duper…" /></div>
  if (authState === 'login' || !session) return <><LoginScreen onLogin={login} /><Toasts items={toasts} dismiss={id => setToasts(prev => prev.filter(x => x.id !== id))} /></>
  if (authState === 'mfa') return <MfaScreen onVerified={onVerified} onCancel={logout} />

  const page = pageTitles[activePage] ?? pageTitles.overview
  return <div className="app-shell">
    <aside className={`sidebar ${collapsed ? 'sidebar-collapsed' : ''} ${mobileNav ? 'sidebar-mobile-open' : ''}`}>
      <div className="sidebar-brand"><div className="brand-mark">D<span>.</span></div>{!collapsed && <div className="brand-word"><b>duper<span>control</span></b><small>OWNER CONSOLE</small></div>}<button className="collapse-btn" onClick={() => setCollapsed(!collapsed)} title={collapsed ? 'Expandir menú' : 'Contraer menú'}>{collapsed ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}</button></div>
      <div className="sidebar-scroll">
        <div className="workspace-pill"><span className="workspace-dot" />{!collapsed && <><span>Duper Platform</span><ChevronDown size={14} /></>}</div>
        {navGroups.map(group => <div className="nav-group" key={group.label}><div className="nav-label">{!collapsed ? group.label : '•••'}</div>{group.items.map(item => <button key={item.id} className={`nav-item ${activePage === item.id ? 'nav-active' : ''}`} onClick={() => { setActivePage(item.id); setMobileNav(false) }} title={collapsed ? item.label : undefined}><item.icon size={18} strokeWidth={1.8} /><span>{item.label}</span>{item.id === 'reports' && (overview?.counts.openReports ?? 0) > 0 && <i className="nav-count">{overview?.counts.openReports}</i>}</button>)}</div>)}
      </div>
      <div className="sidebar-bottom"><div className="owner-card"><Avatar name={ownerEmail} size="sm" />{!collapsed && <div className="owner-meta"><b>Propietario</b><span>{ownerEmail}</span></div>}<StatusPill tone="success">{collapsed ? '●' : 'Seguro'}</StatusPill></div><button className="nav-item logout-nav" onClick={logout}><LogOut size={17} /><span>Cerrar sesión</span></button></div>
    </aside>
    <main className="main-area">
      <header className="topbar"><button className="mobile-menu-btn icon-btn" onClick={() => setMobileNav(!mobileNav)}><Menu size={20} /></button><div className="breadcrumb"><span>DUPer</span><ChevronRight size={14} /><b>{page.title}</b></div><div className="topbar-right"><span className="live-indicator"><i />Sistema operativo</span><span className="topbar-divider" /><span className="topbar-time"><Clock3 size={14} />{lastRefresh ? `Actualizado ${lastRefresh.toLocaleTimeString('es', { hour: '2-digit', minute: '2-digit' })}` : 'Sin sincronizar'}</span><button className="icon-btn" title="Actualizar resumen" onClick={() => { setRefreshKey(x => x + 1); refreshOverview() }}><RefreshCw size={17} className={overviewBusy ? 'spin' : ''} /></button></div></header>
      <div className="page-content"><div className="page-heading"><div><div className="page-overline">DUPer PLATFORM / ADMIN</div><h1>{page.title}</h1><p>{page.subtitle}</p></div><div className="heading-right"><div className="secure-chip"><ShieldCheck size={14} /> AAL2 protegido</div></div></div>
        <AnimatePresence mode="wait"><motion.div key={activePage} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -5 }} transition={{ duration: .18 }}>
          {activePage === 'overview' && <OverviewPage data={overview} loading={!overview} refreshing={overviewBusy} onRefresh={() => refreshOverview()} />}
          {activePage === 'users' && <UsersPage notify={notify} />}
          {activePage === 'servers' && <ServersPage notify={notify} />}
          {activePage === 'reports' && <ReportsPage notify={notify} />}
          {activePage === 'accounts' && <AccountsPage notify={notify} />}
          {activePage === 'files' && <FilesPage notify={notify} />}
          {activePage === 'database' && <DatabasePage data={overview} onRefresh={() => refreshOverview()} />}
          {activePage === 'audit' && <AuditPage />}
        </motion.div></AnimatePresence>
      </div>
      <footer className="app-footer"><span>© {new Date().getFullYear()} Duper · Control Center</span><span><i /> Datos protegidos y cifrados en tránsito</span></footer>
    </main>
    {mobileNav && <button className="mobile-backdrop" onClick={() => setMobileNav(false)} aria-label="Cerrar menú" />}
    <Toasts items={toasts} dismiss={id => setToasts(prev => prev.filter(x => x.id !== id))} />
  </div>
}

function friendlyError(error: unknown) {
  const code = error instanceof Error ? error.message : String(error)
  const map: Record<string, string> = {
    'Invalid login credentials': 'Correo o contraseña incorrectos.',
    UNAUTHORIZED: 'La sesión ha caducado. Inicia sesión de nuevo.',
    NOT_AN_ADMIN_OWNER: 'Esta cuenta no está autorizada como Dueño de Duper.',
    ADMIN_SETUP_REQUIRED: 'La consola aún no está configurada en Supabase. Revisa el SQL de instalación y la lista de Dueños.',
    MFA_REQUIRED: 'Completa la verificación en dos pasos.',
    MFA_NOT_VERIFIED: 'La verificación en dos pasos no ha sido completada.',
    USER_NOT_FOUND: 'No se encontró el usuario.',
    SERVER_NOT_FOUND: 'No se encontró el servidor.',
    FILE_STILL_REFERENCED: 'Este archivo sigue conectado a un mensaje y no se puede eliminar.',
    FILE_DELETE_REQUIRES_ATTACHMENT_REFERENCE_CHECK: 'Este tipo de archivo requiere una comprobación especial de referencias.',
    RESET_EMAIL_FAILED: 'No se pudo enviar el correo de recuperación.',
    EMAIL_UPDATE_FAILED: 'No se pudo actualizar el correo de acceso.',
    BAN_UPDATE_FAILED: 'No se pudo aplicar el bloqueo global.',
    INTERNAL_ERROR: 'Ocurrió un error interno. Revisa los registros de la función admin.',
  }
  return map[code] ?? code.replaceAll('_', ' ').toLowerCase().replace(/^./, c => c.toUpperCase())
}

function StatCard({ icon: Icon, label, value, note, accent = 'violet', loading = false }: { icon: LucideIcon; label: string; value: string | number; note?: string; accent?: string; loading?: boolean }) {
  return <div className={`stat-card accent-${accent}`}><div className="stat-top"><span className="stat-icon"><Icon size={18} /></span><span className="stat-label">{label}</span><MoreHorizontal size={17} className="muted-icon" /></div><div className="stat-value">{loading ? <span className="skeleton skeleton-value" /> : value}</div>{note && <div className="stat-note">{note}</div>}<span className="stat-glow" /></div>
}

function OverviewPage({ data, loading, refreshing, onRefresh }: { data: Overview | null; loading: boolean; refreshing: boolean; onRefresh: () => void }) {
  const db = data?.database ?? {}
  const cards = [
    { icon: Users, label: 'Usuarios registrados', value: data?.counts.users.toLocaleString('es') ?? '—', note: 'Perfiles en Duper', accent: 'violet' },
    { icon: Server, label: 'Servidores', value: data?.counts.servers.toLocaleString('es') ?? '—', note: 'Comunidades creadas', accent: 'blue' },
    { icon: Activity, label: 'Sesiones activas', value: data?.counts.activeSessions.toLocaleString('es') ?? '—', note: 'Actividad últimos 90 s', accent: 'green' },
    { icon: ShieldAlert, label: 'Reportes pendientes', value: data?.counts.openReports.toLocaleString('es') ?? '—', note: `${data?.counts.reports ?? 0} reportes recibidos`, accent: 'orange' },
  ]
  return <div className="page-stack">
    <div className="hero-banner"><div className="hero-copy"><div className="hero-kicker"><Sparkles size={14} /> PANEL DE ADMINISTRACIÓN</div><h2>Todo bajo control.<br /><span>Un solo lugar.</span></h2><p>Supervisa la actividad, administra comunidades y mantén Duper en perfecto estado.</p><div className="hero-actions"><button className="primary-btn" onClick={onRefresh}><RefreshCw size={15} className={refreshing ? 'spin' : ''} /> Sincronizar ahora</button><span><i className="pulse-dot" /> Monitor en vivo · 15 s</span></div></div><div className="hero-art"><div className="hero-ring ring-a" /><div className="hero-ring ring-b" /><div className="hero-core"><div className="hero-core-mark">D<span>.</span></div><small>CONTROL</small></div><div className="floating-chip chip-a"><Activity size={14} /> LIVE</div><div className="floating-chip chip-b"><ShieldCheck size={14} /> SECURE</div><div className="hero-orbit orbit-one" /><div className="hero-orbit orbit-two" /></div></div>
    <div className="stat-grid">{cards.map((c, i) => <StatCard key={c.label} {...c} loading={loading} />)}</div>
    <div className="overview-grid"><div className="panel-card infra-panel"><div className="panel-head"><div><div className="eyebrow">INFRAESTRUCTURA</div><h3>Salud del sistema</h3></div><StatusPill tone="success">Conectado</StatusPill></div><div className="infra-metrics"><div><span className="infra-icon"><Database size={17} /></span><div><small>Base de datos</small><b>{formatBytes(db.database_bytes)}</b><em>Postgres · tamaño actual</em></div></div><div><span className="infra-icon blue"><HardDrive size={17} /></span><div><small>Archivos Duper</small><b>{formatBytes(db.storage_file_bytes)}</b><em>{Number(db.storage_file_count ?? 0).toLocaleString('es')} registros</em></div></div><div><span className="infra-icon green"><Gauge size={17} /></span><div><small>Conexiones DB</small><b>{db.active_connections ?? '—'} <small>/ {db.max_connections ?? '—'}</small></b><em>Conexiones cliente actuales</em></div></div><div><span className="infra-icon orange"><Zap size={17} /></span><div><small>Latencia SQL (RPC)</small><b>{data?.databaseLatencyMs ?? '—'} <small>ms</small></b><em>Medida en la consulta del panel</em></div></div></div><div className="panel-foot"><span>Medición: {data ? formatDate(data.sampledAt) : '—'}</span><button className="text-btn" onClick={onRefresh}>Ver métricas <ArrowUpRight size={14} /></button></div></div>
      <div className="panel-card attention-panel"><div className="panel-head"><div><div className="eyebrow">CENTRO DE ATENCIÓN</div><h3>Prioridades</h3></div><span className="attention-count">{data?.counts.openReports ?? '—'}</span></div><div className="attention-item"><div className="attention-icon warning"><ShieldAlert size={17} /></div><div><b>Reportes por revisar</b><span>Revisa avisos de usuarios y contenido.</span></div><span className="attention-value">{data?.counts.openReports ?? '—'}</span></div><div className="attention-item"><div className="attention-icon info"><Users size={17} /></div><div><b>Comunidad</b><span>Miembros en servidores.</span></div><span className="attention-value">{data?.counts.members?.toLocaleString('es') ?? '—'}</span></div><div className="attention-item"><div className="attention-icon purple"><MessageSquareText size={17} /></div><div><b>Mensajes</b><span>Registros de mensajes guardados.</span></div><span className="attention-value">{data?.counts.messages?.toLocaleString('es') ?? '—'}</span></div></div></div>
    <div className="panel-card activity-panel"><div className="panel-head"><div><div className="eyebrow">TRAZABILIDAD</div><h3>Actividad administrativa reciente</h3></div><span className="subtle-label">Acciones desde Duper Control</span></div>{(data?.recentActivity?.length ?? 0) ? <div className="activity-list">{data!.recentActivity.map((item: any) => <div className="activity-row" key={item.id}><span className="activity-dot" /><div className="activity-main"><b>{humanAction(item.action)}</b><span>{item.target_type ?? 'Sistema'} · {item.target_id ?? '—'}</span></div><time>{formatDate(item.created_at)}</time></div>)}</div> : <EmptyState icon={Activity} title="Sin acciones registradas" text="Las operaciones administrativas aparecerán aquí con su historial." />}</div>
  </div>
}

function Pager({ page, total, perPage, onChange }: { page: number; total: number; perPage: number; onChange: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / perPage))
  return <div className="pager"><span>{total.toLocaleString('es')} resultados · Página {page} de {pages}</span><div><button className="icon-btn" disabled={page <= 1} onClick={() => onChange(page - 1)}><ChevronLeft size={16} /></button><button className="icon-btn" disabled={page >= pages} onClick={() => onChange(page + 1)}><ChevronRight size={16} /></button></div></div>
}

function SearchBox({ value, onChange, placeholder = 'Buscar…' }: { value: string; onChange: (value: string) => void; placeholder?: string }) {
  return <div className="search-box"><Search size={16} /><input value={value} onChange={e => onChange(e.target.value)} placeholder={placeholder} /><kbd>⌕</kbd></div>
}

function UserDrawer({ userId, onClose, notify, onChanged }: { userId: string; onClose: () => void; notify: (text: string, kind?: ToastMessage['kind']) => void; onChanged: () => void }) {
  const [detail, setDetail] = useState<any>(null)
  const [loading, setLoading] = useState(true)
  const [name, setName] = useState('')
  const [username, setUsername] = useState('')
  const [discriminator, setDiscriminator] = useState('')
  const [pronouns, setPronouns] = useState('')
  const [email, setEmail] = useState('')
  const [reason, setReason] = useState('')
  const [advancedProfile, setAdvancedProfile] = useState('{}')
  const [busy, setBusy] = useState(false)
  const load = useCallback(async () => {
    setLoading(true)
    try { const result = await adminCall<any>('users.detail', { id: userId }); setDetail(result); setName(result.user.display_name ?? ''); setUsername(result.user.username ?? ''); setDiscriminator(result.user.discriminator ?? ''); setPronouns(result.user.pronouns ?? ''); setEmail(result.account?.email ?? ''); setAdvancedProfile(JSON.stringify({ flags: result.user.flags ?? 0, badges: result.user.badges ?? 0, privileged: result.user.privileged ?? false, status: result.user.status ?? null, profile: result.user.profile ?? null, bot: result.user.bot ?? null }, null, 2)) }
    catch (e) { notify(friendlyError(e), 'error') } finally { setLoading(false) }
  }, [userId, notify])
  useEffect(() => { load() }, [load])
  const run = async (fn: () => Promise<any>, success: string) => { setBusy(true); try { await fn(); notify(success); await load(); onChanged() } catch (e) { notify(friendlyError(e), 'error') } finally { setBusy(false) } }
  const saveProfile = () => { let extra: any; try { extra = JSON.parse(advancedProfile || '{}') } catch { notify('Los campos avanzados deben contener JSON válido.', 'error'); return }; if (!extra || typeof extra !== 'object' || Array.isArray(extra)) { notify('Los campos avanzados deben ser un objeto JSON.', 'error'); return }; return run(() => adminCall('users.update', { id: userId, patch: { display_name: name, username, discriminator, pronouns, ...extra }, reason }), 'Perfil actualizado.') }
  const updateEmail = () => run(() => adminCall('users.email', { id: userId, email, reason }), 'Correo de acceso actualizado.')
  const banned = Boolean(detail?.account?.bannedUntil && new Date(detail.account.bannedUntil).getTime() > Date.now())
  return <Modal title="Perfil de usuario" onClose={onClose} wide>
    {loading ? <Spinner label="Cargando perfil completo…" /> : !detail ? <EmptyState title="No disponible" text="No fue posible cargar este perfil." /> : <div className="drawer-content">
      <div className="profile-hero"><Avatar name={detail.user.display_name || detail.user.username} image={detail.user.avatarUrl} size="lg" /><div className="profile-title"><h3>{detail.user.display_name || detail.user.username}</h3><span>@{detail.user.username}#{detail.user.discriminator}</span><small>{detail.user.id}</small></div><StatusPill tone={banned ? 'danger' : 'success'}>{banned ? 'Bloqueado globalmente' : 'Cuenta activa'}</StatusPill></div>
      <div className="detail-grid"><div className="detail-card"><small>Correo de Auth</small><b>{detail.account?.email ?? 'Sin cuenta Auth'}</b></div><div className="detail-card"><small>Proveedor</small><b>{(detail.account?.providers ?? []).join(', ') || 'No disponible'}</b></div><div className="detail-card"><small>Registro</small><b>{formatDate(detail.account?.createdAt || detail.user.created_at)}</b></div><div className="detail-card"><small>Último acceso</small><b>{formatDate(detail.account?.lastSignInAt)}</b></div></div>
      <div className="drawer-section"><h4><AtSign size={16} /> Identidades vinculadas</h4>{detail.account?.identities?.length ? <div className="identity-list">{detail.account.identities.map((identity: any, i: number) => <div key={`${identity.provider}-${i}`}><span className="identity-icon"><Fingerprint size={16} /></span><div><b>{identity.provider}</b><small>{identity.email || identity.displayName || identity.username || identity.identityId}</small></div><span className="right-muted">{formatDate(identity.lastSignInAt)}</span></div>)}</div> : <p className="muted-copy">No se encontraron identidades vinculadas.</p>}</div>
      <div className="drawer-section"><h4><Settings2 size={16} /> Editar perfil de Duper</h4><div className="form-grid"><label>Nombre visible<input value={name} onChange={e => setName(e.target.value)} /></label><label>Nombre de usuario<input value={username} onChange={e => setUsername(e.target.value)} /></label><label>Discriminador<input value={discriminator} onChange={e => setDiscriminator(e.target.value)} /></label><label>Pronombres<input value={pronouns} onChange={e => setPronouns(e.target.value)} /></label><label>Motivo de cambio<input value={reason} onChange={e => setReason(e.target.value)} placeholder="Motivo interno (opcional)" /></label><label className="full-span">Datos avanzados (JSON): flags, badges, privileged, status, profile y bot<textarea rows={8} value={advancedProfile} onChange={e => setAdvancedProfile(e.target.value)} spellCheck={false} /></label></div><button className="primary-btn" disabled={busy} onClick={saveProfile}><Check size={15} /> Guardar cambios</button></div>
      <div className="drawer-section"><h4><Mail size={16} /> Administración de acceso</h4><div className="form-grid"><label>Correo asociado<input type="email" value={email} onChange={e => setEmail(e.target.value)} /></label><div className="action-stack"><button className="secondary-btn" disabled={busy || !email} onClick={updateEmail}>Actualizar correo</button><button className="secondary-btn" disabled={busy} onClick={() => run(() => adminCall('users.reset', { id: userId, reason }), 'Correo de recuperación enviado.')}>Enviar recuperación de contraseña</button></div></div><p className="security-note"><Lock size={14} /> Las contraseñas actuales no son legibles. El restablecimiento se realiza mediante el flujo seguro de Auth.</p></div>
      <div className="drawer-section"><h4><Smartphone size={16} /> Sesiones y dispositivos</h4><div className="session-list">{detail.sessions?.length ? detail.sessions.map((session: any) => <div key={session.id}><span><Smartphone size={16} /></span><div><b>{session.name || 'Dispositivo'}</b><small>Última actividad: {formatDate(session.last_active_at)}</small></div><StatusPill tone={new Date(session.last_active_at).getTime() > Date.now() - 90000 ? 'success' : 'neutral'}>{new Date(session.last_active_at).getTime() > Date.now() - 90000 ? 'Activa' : 'Inactiva'}</StatusPill></div>) : <p className="muted-copy">No hay sesiones registradas.</p>}</div><button className="secondary-btn danger-outline" disabled={busy || !detail.sessions?.length} onClick={() => run(() => adminCall('users.sessions.revoke', { id: userId, reason }), 'Sesiones revocadas.')}>Revocar todas las sesiones</button></div>
      <div className="drawer-section"><h4><Server size={16} /> Servidores del usuario</h4>{detail.memberships?.length ? <div className="compact-list">{detail.memberships.map((m: any) => <div key={m.server_id}><span>{m.server?.name ?? m.server_id}</span><small>{(m.roles ?? []).length} roles · Entró {formatDate(m.joined_at)}</small></div>)}</div> : <p className="muted-copy">No pertenece a ningún servidor.</p>}</div>
      <div className="drawer-section"><h4><ShieldAlert size={16} /> Reportes enviados</h4>{detail.reportsFiled?.length ? detail.reportsFiled.map((r: any) => <div className="mini-report" key={r.id}><b>{r.report_reason}</b><span>{r.report_type} · {formatDate(r.created_at)}</span></div>) : <p className="muted-copy">Este usuario no ha enviado reportes.</p>}</div>
      <div className="drawer-danger"><div><b>{banned ? 'Levantar bloqueo global' : 'Bloquear cuenta globalmente'}</b><span>{banned ? 'Permitir que vuelva a acceder a Duper.' : 'Impedirá el acceso y revocará las sesiones de Duper.'}</span></div><button className={banned ? 'secondary-btn' : 'danger-btn'} disabled={busy} onClick={() => run(() => adminCall(banned ? 'users.unban' : 'users.ban', { id: userId, duration: '876000h', reason }), banned ? 'Bloqueo global retirado.' : 'Cuenta bloqueada y sesiones revocadas.')}>{banned ? <Check size={15} /> : <Ban size={15} />}{banned ? 'Desbloquear' : 'Bloquear cuenta'}</button></div>
    </div>}
  </Modal>
}

function UsersPage({ notify }: { notify: (text: string, kind?: ToastMessage['kind']) => void }) {
  const [items, setItems] = useState<UserRow[]>([]); const [page, setPage] = useState(1); const [total, setTotal] = useState(0); const [search, setSearch] = useState(''); const [loading, setLoading] = useState(true); const [selected, setSelected] = useState<string | null>(null); const [reload, setReload] = useState(0)
  useEffect(() => { let alive = true; setLoading(true); const timer = window.setTimeout(() => adminCall<any>('users.list', { page, perPage: 20, search }).then(data => { if (alive) { setItems(data.items); setTotal(data.total) } }).catch(e => notify(friendlyError(e), 'error')).finally(() => { if (alive) setLoading(false) }), 280); return () => { alive = false; window.clearTimeout(timer) } }, [page, search, reload, notify])
  return <div className="page-stack"><SectionHeader eyebrow="DIRECTORIO" title="Todos los usuarios" text="Consulta cuentas, perfiles, identidades y controles de acceso." action={<span className="count-chip"><Users size={14} /> {total.toLocaleString('es')} cuentas</span>} /><div className="toolbar"><SearchBox value={search} onChange={v => { setSearch(v); setPage(1) }} placeholder="Buscar por nombre, usuario, correo o ID" /><button className="secondary-btn" onClick={() => setReload(x => x + 1)}><RefreshCw size={15} /> Actualizar</button></div><div className="panel-card table-panel"><div className="table-scroll"><table><thead><tr><th>USUARIO</th><th>CUENTA</th><th>ESTADO</th><th>REGISTRO</th><th /></tr></thead><tbody>{loading ? <tr><td colSpan={5}><Spinner /></td></tr> : items.map(user => <tr key={user.id} onClick={() => setSelected(user.id)} className="click-row"><td><div className="user-cell"><Avatar name={user.display_name || user.username} image={user.avatarUrl} /><div><b>{user.display_name || user.username}</b><span>@{user.username}#{user.discriminator}</span></div></div></td><td><div className="account-cell"><b>{user.account?.email ?? user.email ?? '—'}</b><span>{(user.account?.providers ?? []).join(', ') || 'Cuenta local'}</span></div></td><td><StatusPill tone={user.account?.bannedUntil && new Date(user.account.bannedUntil).getTime() > Date.now() ? 'danger' : 'success'}>{user.account?.bannedUntil && new Date(user.account.bannedUntil).getTime() > Date.now() ? 'Bloqueado' : 'Activo'}</StatusPill></td><td className="date-cell">{formatDate(user.created_at)}</td><td><button className="icon-btn" onClick={e => { e.stopPropagation(); setSelected(user.id) }}><ChevronRight size={17} /></button></td></tr>)}{!loading && !items.length && <tr><td colSpan={5}><EmptyState icon={Users} title="No hay resultados" text="Prueba con otro nombre, correo o identificador." /></td></tr>}</tbody></table></div><Pager page={page} total={total} perPage={20} onChange={setPage} /></div>{selected && <UserDrawer userId={selected} onClose={() => setSelected(null)} notify={notify} onChanged={() => setReload(x => x + 1)} />}</div>
}

function ServerDrawer({ serverId, onClose, notify, onChanged }: { serverId: string; onClose: () => void; notify: (text: string, kind?: ToastMessage['kind']) => void; onChanged: () => void }) {
  const [detail, setDetail] = useState<any>(null); const [loading, setLoading] = useState(true); const [busy, setBusy] = useState(false); const [name, setName] = useState(''); const [description, setDescription] = useState(''); const [discoverable, setDiscoverable] = useState(false); const [nsfw, setNsfw] = useState(false); const [roles, setRoles] = useState(''); const [advancedSettings, setAdvancedSettings] = useState('{}'); const [reason, setReason] = useState(''); const [selectedChannel, setSelectedChannel] = useState<any>(null); const [channelName, setChannelName] = useState(''); const [channelDescription, setChannelDescription] = useState(''); const [channelSlowmode, setChannelSlowmode] = useState('0'); const [channelNsfw, setChannelNsfw] = useState(false); const [channelLocked, setChannelLocked] = useState(false); const [channelArchived, setChannelArchived] = useState(false); const [channelAdvanced, setChannelAdvanced] = useState('{}'); const [memberRoles, setMemberRoles] = useState<Record<string, string>>({}); const [memberEdits, setMemberEdits] = useState<Record<string, any>>({})
  const load = useCallback(async () => { setLoading(true); try { const d = await adminCall<any>('servers.detail', { id: serverId }); setDetail(d); setName(d.server.name); setDescription(d.server.description ?? ''); setDiscoverable(d.server.discoverable); setNsfw(d.server.nsfw); setRoles(JSON.stringify(d.server.roles ?? {}, null, 2)); setAdvancedSettings(JSON.stringify({ owner_id: d.server.owner_id, default_permissions: d.server.default_permissions, categories: d.server.categories, icon_id: d.server.icon_id, banner_id: d.server.banner_id, flags: d.server.flags, analytics: d.server.analytics, discovery_category: d.server.discovery_category, discovery_tags: d.server.discovery_tags }, null, 2)); setMemberRoles(Object.fromEntries((d.members ?? []).map((m: any) => [m.user_id, (m.roles ?? []).join(', ')]))); setMemberEdits(Object.fromEntries((d.members ?? []).map((m: any) => [m.user_id, { nickname: m.nickname ?? '', pronouns: m.pronouns ?? '', timeout_until: m.timeout_until ?? '' }]))) } catch (e) { notify(friendlyError(e), 'error') } finally { setLoading(false) } }, [serverId, notify])
  useEffect(() => { load() }, [load])
  const run = async (fn: () => Promise<any>, msg: string) => { setBusy(true); try { await fn(); notify(msg); await load(); onChanged() } catch (e) { notify(friendlyError(e), 'error') } finally { setBusy(false) } }
  const save = () => { let parsed: any, advanced: any; try { parsed = JSON.parse(roles || '{}'); advanced = JSON.parse(advancedSettings || '{}') } catch { notify('Revisa el JSON de roles y configuración avanzada.', 'error'); return }; if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed) || !advanced || typeof advanced !== 'object' || Array.isArray(advanced)) { notify('La configuración debe ser un objeto JSON.', 'error'); return }; return run(() => adminCall('servers.update', { id: serverId, reason, patch: { name, description, discoverable, nsfw, roles: parsed, ...advanced } }), 'Servidor actualizado.') }
  return <Modal title="Administración del servidor" onClose={onClose} wide>{loading ? <Spinner label="Cargando servidor…" /> : !detail ? <EmptyState title="Servidor no disponible" text="No se pudo cargar su información." /> : <div className="drawer-content"><div className="server-profile"><div className="server-avatar">{detail.server.iconUrl ? <img src={detail.server.iconUrl} alt="" /> : <Server size={26} />}</div><div><h3>{detail.server.name}</h3><span>{detail.server.id}</span></div><StatusPill tone={detail.server.discoverable ? 'success' : 'neutral'}>{detail.server.discoverable ? 'Descubrible' : 'Privado'}</StatusPill></div><div className="detail-grid"><div className="detail-card"><small>Miembros (contador)</small><b>{detail.server.member_count ?? detail.members.length}</b></div><div className="detail-card"><small>Canales</small><b>{detail.channels.length}</b></div><div className="detail-card"><small>Bloqueos</small><b>{detail.bans.length}</b></div><div className="detail-card"><small>Creado</small><b>{formatDate(detail.server.created_at)}</b></div></div><div className="drawer-section"><h4><Settings2 size={16} /> Configuración general</h4><div className="form-grid"><label>Nombre<input value={name} onChange={e => setName(e.target.value)} /></label><label>Descripción<input value={description} onChange={e => setDescription(e.target.value)} /></label><label className="check-field"><input type="checkbox" checked={discoverable} onChange={e => setDiscoverable(e.target.checked)} /> Visible en descubrir</label><label className="check-field"><input type="checkbox" checked={nsfw} onChange={e => setNsfw(e.target.checked)} /> Contenido +18</label><label className="full-span">Roles (JSON editable)<textarea rows={7} value={roles} onChange={e => setRoles(e.target.value)} spellCheck={false} /></label><label className="full-span">Configuración avanzada (JSON): propietario, permisos, categorías, icono/banner, flags y descubrimiento<textarea rows={7} value={advancedSettings} onChange={e => setAdvancedSettings(e.target.value)} spellCheck={false} /></label><label>Motivo<input value={reason} onChange={e => setReason(e.target.value)} placeholder="Motivo de la modificación" /></label></div><button className="primary-btn" disabled={busy} onClick={save}><Check size={15} /> Guardar configuración</button></div><div className="drawer-section"><h4><MessageSquareText size={16} /> Canales ({detail.channels.length})</h4><div className="channel-list">{detail.channels.map((ch: any) => <div key={ch.id}><span className="channel-kind">{ch.channel_type === 'TextChannel' ? '#' : ch.channel_type === 'ForumChannel' ? '▤' : '◈'}</span><div><b>{ch.name}</b><small>{ch.channel_type} · {ch.archived ? 'Archivado' : 'Activo'} {ch.locked ? '· Bloqueado' : ''}</small></div><button className="secondary-btn" disabled={busy} onClick={() => { setSelectedChannel(ch); setChannelName(ch.name ?? ''); setChannelDescription(ch.description ?? ''); setChannelSlowmode(String(ch.slowmode ?? 0)); setChannelNsfw(Boolean(ch.nsfw)); setChannelLocked(Boolean(ch.locked)); setChannelArchived(Boolean(ch.archived)); setChannelAdvanced(JSON.stringify({ permissions: ch.permissions, default_permissions: ch.default_permissions, role_permissions: ch.role_permissions, active: ch.active, parent_id: ch.parent_id, forum_tags: ch.forum_tags, forum_tag_ids: ch.forum_tag_ids, forum_guidelines: ch.forum_guidelines, forum_require_tag: ch.forum_require_tag, forum_layout: ch.forum_layout, forum_sort_order: ch.forum_sort_order, forum_auto_archive_minutes: ch.forum_auto_archive_minutes, forum_pinned: ch.forum_pinned, default_reaction_emoji: ch.default_reaction_emoji, forum_tag_setting: ch.forum_tag_setting }, null, 2)) }}>Editar</button></div>)}</div>{selectedChannel && <div className="channel-editor"><div className="channel-editor-head"><b>Editar #{selectedChannel.name}</b><button className="icon-btn" onClick={() => setSelectedChannel(null)}><X size={15} /></button></div><div className="form-grid"><label>Nombre<input value={channelName} onChange={e => setChannelName(e.target.value)} /></label><label>Slowmode (segundos)<input type="number" min="0" max="21600" value={channelSlowmode} onChange={e => setChannelSlowmode(e.target.value)} /></label><label className="full-span">Descripción<input value={channelDescription} onChange={e => setChannelDescription(e.target.value)} /></label><label className="check-field"><input type="checkbox" checked={channelNsfw} onChange={e => setChannelNsfw(e.target.checked)} /> NSFW</label><label className="check-field"><input type="checkbox" checked={channelLocked} onChange={e => setChannelLocked(e.target.checked)} /> Bloqueado</label><label className="check-field"><input type="checkbox" checked={channelArchived} onChange={e => setChannelArchived(e.target.checked)} /> Archivado</label><label className="full-span">Opciones avanzadas del canal (JSON)<textarea rows={6} value={channelAdvanced} onChange={e => setChannelAdvanced(e.target.value)} spellCheck={false} /></label></div><button className="primary-btn" disabled={busy} onClick={() => { let extra: any; try { extra = JSON.parse(channelAdvanced || '{}') } catch { notify('La configuración avanzada del canal no es JSON válido.', 'error'); return }; if (!extra || typeof extra !== 'object' || Array.isArray(extra)) { notify('La configuración avanzada debe ser un objeto JSON.', 'error'); return }; return run(() => adminCall('servers.channelUpdate', { id: selectedChannel.id, reason, patch: { name: channelName, description: channelDescription, slowmode: Number(channelSlowmode), nsfw: channelNsfw, locked: channelLocked, archived: channelArchived, ...extra } }), 'Canal actualizado.') }}>Guardar canal</button></div>}</div><div className="drawer-section"><h4><Users size={16} /> Miembros ({detail.members.length})</h4><div className="member-manage-list">{detail.members.map((member: any) => { const banned = detail.bans.some((b: any) => b.user_id === member.user_id); return <div className="member-edit-row" key={member.user_id}><Avatar name={member.user?.display_name || member.user?.username} image={member.user?.avatarUrl} size="sm" /><div><b>{member.user?.display_name || member.user?.username || member.user_id}</b><small>{member.nickname || member.user?.email || member.user_id}</small><input aria-label="Roles del miembro" value={memberRoles[member.user_id] ?? ''} onChange={e => setMemberRoles(prev => ({ ...prev, [member.user_id]: e.target.value }))} placeholder="IDs de roles separados por coma" /><div className="member-edit-fields"><input aria-label="Apodo en el servidor" value={memberEdits[member.user_id]?.nickname ?? ''} onChange={e => setMemberEdits(prev => ({ ...prev, [member.user_id]: { ...prev[member.user_id], nickname: e.target.value } }))} placeholder="Apodo" /><input aria-label="Pronombres" value={memberEdits[member.user_id]?.pronouns ?? ''} onChange={e => setMemberEdits(prev => ({ ...prev, [member.user_id]: { ...prev[member.user_id], pronouns: e.target.value } }))} placeholder="Pronombres" /><input aria-label="Timeout hasta ISO" value={memberEdits[member.user_id]?.timeout_until ?? ''} onChange={e => setMemberEdits(prev => ({ ...prev, [member.user_id]: { ...prev[member.user_id], timeout_until: e.target.value } }))} placeholder="Timeout ISO (vacío = sin timeout)" /></div></div><button className="secondary-btn" disabled={busy} onClick={() => { const rawTimeout = memberEdits[member.user_id]?.timeout_until?.trim() ?? ''; const parsedTimeout = rawTimeout ? new Date(rawTimeout) : null; if (parsedTimeout && Number.isNaN(parsedTimeout.getTime())) { notify('La fecha del timeout no es válida. Usa una fecha ISO, por ejemplo 2026-12-30T18:00:00Z.', 'error'); return }; return run(() => adminCall('servers.memberUpdate', { serverId, userId: member.user_id, reason, patch: { roles: (memberRoles[member.user_id] ?? '').split(',').map(x => x.trim()).filter(Boolean), nickname: memberEdits[member.user_id]?.nickname || null, pronouns: memberEdits[member.user_id]?.pronouns || null, timeout_until: parsedTimeout ? parsedTimeout.toISOString() : null } }), 'Datos del miembro actualizados.') }}>Guardar</button><button className="danger-ghost" disabled={busy || banned} onClick={() => run(() => adminCall('servers.memberBan', { serverId, userId: member.user_id, reason }), 'Miembro bloqueado en el servidor.')}>Ban</button></div> })}{!detail.members.length && <p className="muted-copy">No hay miembros cargados.</p>}</div></div><div className="drawer-section"><h4><Ban size={16} /> Bloqueos del servidor ({detail.bans.length})</h4>{detail.bans.map((ban: any) => <div className="mini-report ban-row" key={ban.user_id}><div><b>{ban.user?.display_name || ban.user?.username || ban.user_id}</b><span>{ban.reason || 'Sin motivo'} · {formatDate(ban.created_at)}</span></div><button className="secondary-btn" disabled={busy} onClick={() => run(() => adminCall('servers.memberUnban', { serverId, userId: ban.user_id, reason: 'Desbloqueo desde Duper Control' }), 'Bloqueo del servidor retirado.')}>Desbloquear</button></div>)}</div></div>}</Modal>
}

function ServersPage({ notify }: { notify: (text: string, kind?: ToastMessage['kind']) => void }) {
  const [items, setItems] = useState<ServerRow[]>([]); const [page, setPage] = useState(1); const [total, setTotal] = useState(0); const [search, setSearch] = useState(''); const [loading, setLoading] = useState(true); const [selected, setSelected] = useState<string | null>(null); const [reload, setReload] = useState(0)
  useEffect(() => { let alive = true; setLoading(true); const timer = window.setTimeout(() => adminCall<any>('servers.list', { page, perPage: 20, search }).then(d => { if (alive) { setItems(d.items); setTotal(d.total) } }).catch(e => notify(friendlyError(e), 'error')).finally(() => { if (alive) setLoading(false) }), 250); return () => { alive = false; window.clearTimeout(timer) } }, [page, search, reload, notify])
  return <div className="page-stack"><SectionHeader eyebrow="COMUNIDADES" title="Servidores de Duper" text="Administra comunidades, configura roles y revisa a sus miembros." action={<span className="count-chip"><Server size={14} /> {total.toLocaleString('es')} servidores</span>} /><div className="toolbar"><SearchBox value={search} onChange={v => { setSearch(v); setPage(1) }} placeholder="Buscar servidor por nombre o ID" /><button className="secondary-btn" onClick={() => setReload(x => x + 1)}><RefreshCw size={15} /> Actualizar</button></div><div className="server-grid">{loading ? <div className="panel-card"><Spinner /></div> : items.map(server => <button className="server-card" key={server.id} onClick={() => setSelected(server.id)}><div className="server-card-top"><div className="server-avatar small">{server.iconUrl ? <img src={server.iconUrl} alt="" loading="lazy" /> : <Server size={19} />}</div><StatusPill tone={server.discoverable ? 'success' : 'neutral'}>{server.discoverable ? 'Público' : 'Privado'}</StatusPill></div><h3>{server.name}</h3><p>{server.description || 'Sin descripción disponible.'}</p><div className="server-card-foot"><span><Users size={14} /> {server.member_count ?? '—'} miembros</span><span>{server.owner?.display_name || server.owner?.username || 'Propietario'}</span><ChevronRight size={15} /></div></button>)}{!loading && !items.length && <div className="panel-card"><EmptyState icon={Server} title="No hay servidores" text="No se encontraron comunidades con esos filtros." /></div>}</div><Pager page={page} total={total} perPage={20} onChange={setPage} />{selected && <ServerDrawer serverId={selected} onClose={() => setSelected(null)} notify={notify} onChanged={() => setReload(x => x + 1)} />}</div>
}

function ReportsPage({ notify }: { notify: (text: string, kind?: ToastMessage['kind']) => void }) {
  const [items, setItems] = useState<ReportRow[]>([]); const [page, setPage] = useState(1); const [total, setTotal] = useState(0); const [status, setStatus] = useState(''); const [loading, setLoading] = useState(true); const [selected, setSelected] = useState<ReportRow | null>(null); const [reportNote, setReportNote] = useState(''); const [busyId, setBusyId] = useState(''); const [reload, setReload] = useState(0)
  const load = useCallback(async () => { setLoading(true); try { const d = await adminCall<any>('reports.list', { page, perPage: 20, status }); setItems(d.items); setTotal(d.total) } catch (e) { notify(friendlyError(e), 'error') } finally { setLoading(false) } }, [page, status, notify])
  useEffect(() => { load() }, [load, reload])
  useEffect(() => { setReportNote(selected?.resolution_note ?? '') }, [selected?.id])
  const setState = async (report: ReportRow, next: string) => { setBusyId(report.id); try { await adminCall('reports.update', { id: report.id, status: next, note: reportNote }); notify('Estado y nota del reporte actualizados.'); await load(); if (selected?.id === report.id) setSelected({ ...report, status: next, resolution_note: reportNote }) } catch (e) { notify(friendlyError(e), 'error') } finally { setBusyId('') } }
  return <div className="page-stack"><SectionHeader eyebrow="SEGURIDAD Y CONFIANZA" title="Bandeja de reportes" text="Reportes reales enviados desde la APK, con autor, objetivo, motivo y contexto." action={<span className="count-chip"><ShieldAlert size={14} /> {total.toLocaleString('es')} registros</span>} /><div className="toolbar"><div className="filter-select"><Filter size={15} /><select value={status} onChange={e => { setStatus(e.target.value); setPage(1) }}><option value="">Todos los estados</option><option value="open">Pendientes</option><option value="reviewing">En revisión</option><option value="resolved">Resueltos</option><option value="dismissed">Descartados</option></select><ChevronDown size={14} /></div><button className="secondary-btn" onClick={() => setReload(x => x + 1)}><RefreshCw size={15} /> Actualizar</button></div><div className="reports-layout"><div className="panel-card report-list-panel">{loading ? <Spinner label="Cargando reportes…" /> : items.length ? items.map(report => <button key={report.id} className={`report-item ${selected?.id === report.id ? 'report-selected' : ''}`} onClick={() => setSelected(report)}><div className="report-item-top"><span className="report-type">{report.report_type}</span><StatusPill tone={report.status === 'open' ? 'warning' : report.status === 'reviewing' ? 'info' : report.status === 'resolved' ? 'success' : 'neutral'}>{reportStatus(report.status)}</StatusPill></div><b>{report.report_reason}</b><span className="report-target">Objetivo: {report.target?.kind === 'user' ? `@${report.target.username}` : report.target?.kind === 'server' ? report.target.name : report.target?.kind === 'message' ? 'Mensaje' : report.target_id}</span><div className="report-item-foot"><span>Por {report.reporter?.display_name || report.reporter?.username || report.reporter_id}</span><time>{formatDate(report.created_at)}</time></div></button>) : <EmptyState icon={ShieldCheck} title="Todo despejado" text="No hay reportes para este filtro." />}<Pager page={page} total={total} perPage={20} onChange={setPage} /></div><div className="panel-card report-detail-panel">{selected ? <><div className="panel-head"><div><div className="eyebrow">DETALLE DEL REPORTE</div><h3>{selected.report_reason}</h3></div><StatusPill tone={selected.status === 'open' ? 'warning' : selected.status === 'reviewing' ? 'info' : selected.status === 'resolved' ? 'success' : 'neutral'}>{reportStatus(selected.status)}</StatusPill></div><div className="report-info-grid"><div><small>Identificador</small><b>{selected.id}</b></div><div><small>Tipo</small><b>{selected.report_type}</b></div><div><small>Fecha</small><b>{formatDate(selected.created_at)}</b></div><div><small>Reportado</small><b>{selected.target?.username ? `@${selected.target.username}` : selected.target?.name || selected.target_id}</b></div></div><div className="report-block"><small>QUIÉN LO REPORTÓ</small><div className="user-cell"><Avatar name={selected.reporter?.display_name || selected.reporter?.username} image={selected.reporter?.avatarUrl} /><div><b>{selected.reporter?.display_name || selected.reporter?.username || selected.reporter_id}</b><span>{selected.reporter?.email ?? selected.reporter_id}</span></div></div></div><div className="report-block"><small>OBJETIVO REPORTADO</small>{selected.target?.kind === 'user' ? <div className="user-cell"><Avatar name={selected.target.display_name || selected.target.username} image={selected.target.avatarUrl} /><div><b>{selected.target.display_name || selected.target.username}</b><span>@{selected.target.username} · {selected.target.email ?? 'Correo no disponible'}</span></div></div> : selected.target?.kind === 'message' ? <div className="quoted-content">{selected.target.content || '[Mensaje sin contenido]'}<small>Autor: {selected.target.author?.display_name || selected.target.author?.username || selected.target.author_id} · Canal: {selected.target.channel_id}</small></div> : selected.target?.kind === 'server' ? <div className="quoted-content"><b>{selected.target.name}</b><small>{selected.target.member_count} miembros · Propietario: {selected.target.owner_id}</small></div> : <div className="quoted-content">No se encontró el objetivo. ID: {selected.target_id}</div>}</div><div className="report-block"><small>CONTEXTO AÑADIDO</small><p>{selected.additional_context || 'No se añadió contexto adicional.'}</p></div><div className="report-block"><small>NOTA INTERNA DE MODERACIÓN</small><textarea className="report-note" rows={3} value={reportNote} onChange={e => setReportNote(e.target.value)} maxLength={4000} placeholder="Registra la investigación, la decisión y los detalles internos…" /></div><div className="report-actions"><button className="secondary-btn" disabled={busyId === selected.id} onClick={() => setState(selected, 'reviewing')}><Eye size={15} /> Revisar</button><button className="secondary-btn" disabled={busyId === selected.id} onClick={() => setState(selected, 'resolved')}><Check size={15} /> Resolver</button><button className="danger-ghost" disabled={busyId === selected.id} onClick={() => setState(selected, 'dismissed')}>Descartar</button></div>{(selected.target?.kind === 'user' || (selected.target?.kind === 'message' && selected.target?.author?.id)) && <div className="report-ban-row"><div><b>Acción de moderación global</b><span>Bloquea la cuenta responsable y revoca sus sesiones de Duper.</span></div><button className="danger-btn" disabled={busyId === selected.id} onClick={async () => { const targetId = selected.target.kind === 'user' ? selected.target.id : selected.target.author.id; if (!confirm('¿Bloquear globalmente esta cuenta? Se revocarán sus sesiones.')) return; setBusyId(selected.id); try { await adminCall('users.ban', { id: targetId, duration: '876000h', reason: `Reporte ${selected.id}: ${selected.report_reason}` }); notify('Cuenta bloqueada globalmente.'); await load() } catch (e) { notify(friendlyError(e), 'error') } finally { setBusyId('') } }}><Ban size={14} /> Bloquear cuenta</button></div>}</> : <EmptyState icon={FileText} title="Selecciona un reporte" text="Aquí aparecerán el usuario que reportó, el objetivo, el motivo y el contexto." />}</div></div></div>
}
function reportStatus(status: string) { return ({ open: 'Pendiente', reviewing: 'En revisión', resolved: 'Resuelto', dismissed: 'Descartado' } as Record<string, string>)[status] ?? status }

function AccountsPage({ notify }: { notify: (text: string, kind?: ToastMessage['kind']) => void }) {
  const [items, setItems] = useState<any[]>([]); const [search, setSearch] = useState(''); const [page, setPage] = useState(1); const [total, setTotal] = useState(0); const [loading, setLoading] = useState(true); const [selected, setSelected] = useState<string | null>(null)
  useEffect(() => { let alive = true; setLoading(true); const timer = window.setTimeout(() => adminCall<any>('accounts.list', { page, perPage: 25, search }).then(d => { if (alive) { setItems(d.items); setTotal(d.total) } }).catch(e => notify(friendlyError(e), 'error')).finally(() => { if (alive) setLoading(false) }), 250); return () => { alive = false; window.clearTimeout(timer) } }, [page, search, notify])
  return <div className="page-stack"><SectionHeader eyebrow="IDENTIDAD Y AUTENTICACIÓN" title="Cuentas asociadas" text="Vinculación entre los perfiles de Duper y las identidades de Supabase Auth." /><div className="toolbar"><SearchBox value={search} onChange={v => { setSearch(v); setPage(1) }} placeholder="Buscar por correo, usuario o ID" /><span className="subtle-label">{total.toLocaleString('es')} cuentas vinculadas</span></div><div className="panel-card table-panel"><div className="table-scroll"><table><thead><tr><th>PERFIL</th><th>CORREO AUTH</th><th>PROVEEDORES</th><th>VERIFICACIÓN</th><th>ÚLTIMO ACCESO</th></tr></thead><tbody>{loading ? <tr><td colSpan={5}><Spinner /></td></tr> : items.map(row => <tr key={row.id} className="click-row" onClick={() => setSelected(row.id)}><td><div className="user-cell"><Avatar name={row.display_name || row.username} image={row.avatarUrl} /><div><b>{row.display_name || row.username}</b><span>@{row.username}</span></div></div></td><td>{row.email || '—'}</td><td><div className="provider-pills">{(row.providers ?? []).map((p: string) => <span key={p}>{p}</span>)}</div></td><td><StatusPill tone={row.emailConfirmed ? 'success' : 'warning'}>{row.emailConfirmed ? 'Confirmado' : 'Pendiente'}</StatusPill></td><td className="date-cell">{formatDate(row.lastSignInAt)}</td></tr>)}{!loading && !items.length && <tr><td colSpan={5}><EmptyState title="Sin resultados" text="No se encontraron cuentas asociadas." /></td></tr>}</tbody></table></div><Pager page={page} total={total} perPage={25} onChange={setPage} /></div>{selected && <UserDrawer userId={selected} onClose={() => setSelected(null)} notify={notify} onChanged={() => setPage(1)} />}</div>
}

function FilesPage({ notify }: { notify: (text: string, kind?: ToastMessage['kind']) => void }) {
  const [items, setItems] = useState<any[]>([]); const [page, setPage] = useState(1); const [total, setTotal] = useState(0); const [search, setSearch] = useState(''); const [loading, setLoading] = useState(true); const [busyId, setBusyId] = useState('')
  const load = useCallback(async () => { setLoading(true); try { const d = await adminCall<any>('files.list', { page, perPage: 25, search }); setItems(d.items); setTotal(d.total) } catch (e) { notify(friendlyError(e), 'error') } finally { setLoading(false) } }, [page, search, notify])
  useEffect(() => { load() }, [load])
  const remove = async (file: any) => { if (!confirm(`Eliminar archivo ${file.filename}? Solo se permite si es un adjunto sin referencias activas.`)) return; setBusyId(file.id); try { await adminCall('files.delete', { id: file.id, reason: 'Eliminación desde panel de administración' }); notify('Archivo huérfano eliminado.'); await load() } catch (e) { notify(friendlyError(e), 'error') } finally { setBusyId('') } }
  const used = items.reduce((sum, file) => sum + Number(file.size || 0), 0)
  return <div className="page-stack"><SectionHeader eyebrow="SUPABASE STORAGE" title="Archivos de Duper" text="Inventario de archivos y previsualizaciones temporales del bucket privado." /><div className="stat-grid three-grid"><StatCard icon={FileImage} label="Archivos en página" value={items.length} note={`${total.toLocaleString('es')} en total`} accent="blue" /><StatCard icon={HardDrive} label="Tamaño de esta página" value={formatBytes(used)} note="Suma de los registros visibles" accent="violet" /><StatCard icon={Lock} label="Bucket" value="Privado" note="duper-files · acceso firmado" accent="green" /></div><div className="toolbar"><SearchBox value={search} onChange={v => { setSearch(v); setPage(1) }} placeholder="Buscar archivo por nombre" /><button className="secondary-btn" onClick={load}><RefreshCw size={15} /> Actualizar</button></div><div className="file-grid">{loading ? <div className="panel-card"><Spinner /></div> : items.map(file => <div className="file-card" key={file.id}><div className="file-preview">{file.previewUrl && /^image\//.test(file.content_type || '') ? <img loading="lazy" src={file.previewUrl} alt="Vista previa" /> : <FileText size={27} />}{file.previewUrl && <a className="preview-open" href={file.previewUrl} target="_blank" rel="noreferrer" title="Abrir vista previa"><ExternalLink size={15} /></a>}</div><div className="file-card-info"><b title={file.filename}>{file.filename}</b><span>{file.tag} · {formatBytes(file.size)}</span><small>{formatDate(file.created_at)}</small></div><div className="file-card-bottom"><code>{file.id}</code>{file.tag === 'attachments' ? <button className="icon-btn danger-icon" disabled={busyId === file.id} onClick={() => remove(file)} title="Eliminar solo si está huérfano"><Trash2 size={15} /></button> : <span className="lock-label"><Lock size={12} /> Referenciado</span>}</div></div>)}{!loading && !items.length && <div className="panel-card"><EmptyState icon={FileImage} title="No hay archivos" text="No se encontraron archivos con este criterio." /></div>}</div><Pager page={page} total={total} perPage={25} onChange={setPage} /><p className="security-note"><Lock size={14} /> Los avatares, banners, iconos y fondos no se eliminan desde aquí para evitar romper perfiles o servidores. Los adjuntos solo se eliminan tras comprobar que no tengan referencias en mensajes.</p></div>
}

function DatabasePage({ data, onRefresh }: { data: Overview | null; onRefresh: () => void }) {
  const db = data?.database ?? {}; const used = Number(db.active_connections ?? 0); const max = Number(db.max_connections ?? 0); const connPct = max ? Math.min(100, used / max * 100) : 0
  const tables = db.table_rows_estimate && typeof db.table_rows_estimate === 'object' ? Object.entries(db.table_rows_estimate).sort((a, b) => Number(b[1]) - Number(a[1])) : []
  return <div className="page-stack"><SectionHeader eyebrow="OBSERVABILIDAD" title="Base de datos e infraestructura" text="Datos obtenidos del proyecto Supabase conectado, sin cifras inventadas." action={<button className="secondary-btn" onClick={onRefresh}><RefreshCw size={15} /> Actualizar métricas</button>} /><div className="infra-top-grid"><div className="panel-card metric-hero-card"><div className="metric-hero-icon"><Database size={20} /></div><small>TAMAÑO ACTUAL DE POSTGRES</small><strong>{formatBytes(db.database_bytes)}</strong><span>Base de datos del proyecto · medición SQL</span><div className="metric-bar"><i style={{ width: '100%' }} /></div><em>El valor es el tamaño real medido; el límite del plan requiere datos de uso de Supabase.</em></div><div className="panel-card connection-card"><div className="panel-head"><div><div className="eyebrow">POSTGRES</div><h3>Conexiones</h3></div><Activity size={18} className="muted-icon" /></div><div className="connection-number">{used}<span> / {max || '—'}</span></div><div className="meter-track"><i style={{ width: `${connPct}%` }} /></div><div className="meter-caption"><span>Utilizadas</span><b>{max ? `${connPct.toFixed(1)}%` : '—'}</b></div><div className="connection-foot">Conexiones cliente observadas por la función de métricas.</div></div></div>{db.platform_disk?.available ? <div className="panel-card disk-capacity-card"><div className="panel-head"><div><div className="eyebrow">CAPACIDAD DEL PROYECTO</div><h3>Disco asignado</h3><p>Medición de infraestructura proporcionada por Supabase.</p></div><HardDrive size={19} className="muted-icon" /></div><div className="disk-capacity-numbers"><strong>{formatBytes(db.platform_disk.usedBytes)}</strong><span>usados de {formatBytes(db.platform_disk.totalBytes)}</span><b>{formatBytes(db.platform_disk.availableBytes)} libres</b></div><div className="meter-track disk-meter"><i style={{ width: `${Math.min(100, Math.max(0, Number(db.platform_disk.usedPercent) || 0))}%` }} /></div><div className="meter-caption"><span>Uso del disco</span><b>{Number(db.platform_disk.usedPercent).toFixed(1)}%</b></div><small className="disk-sample">Muestra: {formatDate(db.platform_disk.sampledAt)}</small></div> : <div className="notice-card"><span className="notice-icon"><Lock size={17} /></span><div><b>Disco de plataforma no conectado</b><p>{db.platform_disk?.configured ? `No se pudo consultar la Management API (${db.platform_disk.error ?? 'sin detalle'}). Comprueba el token y el permiso infra_disk_config_read.` : 'Configura SUPABASE_MANAGEMENT_API_TOKEN en la Edge Function con permiso infra_disk_config_read para mostrar total, usado y espacio libre.'}</p></div></div>}<div className="stat-grid three-grid"><StatCard icon={HardDrive} label="Storage · bucket" value={formatBytes(db.bucket_object_bytes)} note={`${Number(db.bucket_object_count ?? 0).toLocaleString('es')} objetos`} accent="blue" /><StatCard icon={FileImage} label="Metadata de archivos" value={formatBytes(db.storage_file_bytes)} note={`${Number(db.storage_file_count ?? 0).toLocaleString('es')} filas en st_files`} accent="violet" /><StatCard icon={Zap} label="Latencia SQL" value={`${data?.databaseLatencyMs ?? '—'} ms`} note={`RTT panel: ${data?.clientRttMs ?? '—'} ms`} accent="green" /></div><div className="panel-card table-panel"><div className="panel-head"><div><div className="eyebrow">TABLAS PÚBLICAS</div><h3>Estimación de filas por tabla</h3><p>Estadísticas de Postgres; son estimaciones y no un conteo exacto en tiempo real.</p></div><Database size={18} className="muted-icon" /></div>{tables.length ? <div className="table-scroll"><table><thead><tr><th>TABLA</th><th>FILAS ESTIMADAS</th><th>PROPORCIÓN</th></tr></thead><tbody>{tables.map(([name, count]) => <tr key={name}><td><code className="table-name">{name}</code></td><td className="number-cell">{Number(count).toLocaleString('es')}</td><td><div className="table-bar"><i style={{ width: `${Math.max(1, Number(count) / Math.max(1, Number(tables[0][1])) * 100)}%` }} /></div></td></tr>)}</tbody></table></div> : <EmptyState icon={Database} title="Métricas no disponibles" text="Ejecuta el SQL de instalación del panel para habilitar métricas de base de datos." />}</div>{db.platform_metrics?.available ? <div className="panel-card table-panel metric-series-panel"><div className="panel-head"><div><div className="eyebrow">SUPABASE METRICS API</div><h3>Series de rendimiento e infraestructura</h3><p>{Number(db.platform_metrics.seriesCount ?? 0).toLocaleString('es')} series · muestra {formatDate(db.platform_metrics.sampledAt)} · caché de 60 s</p></div><Activity size={18} className="muted-icon" /></div><div className="table-scroll metrics-scroll"><table><thead><tr><th>MÉTRICA</th><th>ETIQUETAS</th><th>VALOR</th></tr></thead><tbody>{db.platform_metrics.series.map((metric: any, i: number) => <tr key={`${metric.name}-${i}`}><td><code className="table-name">{metric.name}</code></td><td><code className="metric-labels">{metric.labels || '—'}</code></td><td className="number-cell">{typeof metric.value === 'number' ? metric.value.toLocaleString('es', { maximumFractionDigits: 4 }) : metric.value}</td></tr>)}</tbody></table></div>{db.platform_metrics.truncated && <p className="security-note">La respuesta superó el límite de lectura del panel; se muestra la primera parte.</p>}</div> : <div className="notice-card"><span className="notice-icon"><Activity size={17} /></span><div><b>Metrics API no conectada</b><p>{db.platform_metrics?.configured ? `No se pudo consultar Metrics API (${db.platform_metrics.error ?? 'sin detalle'}). Comprueba el permiso logs_read.` : 'Configura el token de Management API con permiso logs_read para ver series Prometheus de rendimiento de Postgres e infraestructura.'}</p></div></div>}<div className="notice-grid"><div className="notice-card"><span className="notice-icon"><Gauge size={17} /></span><div><b>Ping y latencia</b><p>La latencia SQL muestra el tiempo de la consulta del panel a Postgres. El RTT del navegador mide el viaje completo a la Edge Function; no es una prueba ICMP de red.</p></div></div><div className="notice-card"><span className="notice-icon"><Cloud size={17} /></span><div><b>Cuota y máximo del plan</b><p>El espacio total/usado/libre y las métricas Prometheus aparecen en los paneles anteriores cuando el token de proyecto está configurado. Las cuotas facturables y el uso por organización requieren permisos Billing/Usage adicionales.</p></div></div><div className="notice-card"><span className="notice-icon"><Clock3 size={17} /></span><div><b>Frecuencia de medición</b><p>Las conexiones y latencia se consultan al refrescar; el tamaño de disco que expone Supabase puede actualizarse con retraso diario, no segundo a segundo.</p></div></div></div><div className="external-dashboard"><div><b>Consola de Supabase</b><span>Gestión de proyecto, plan, cuotas y métricas completas.</span></div><a href="https://supabase.com/dashboard/project/ldvlnrereotnftfuxmyu" target="_blank" rel="noreferrer" className="secondary-btn">Abrir Supabase <ExternalLink size={15} /></a></div></div>
}

function AuditPage() {
  const [items, setItems] = useState<any[]>([]); const [page, setPage] = useState(1); const [total, setTotal] = useState(0); const [loading, setLoading] = useState(true)
  useEffect(() => { let alive = true; setLoading(true); adminCall<any>('audit.list', { page, perPage: 30 }).then(d => { if (alive) { setItems(d.items); setTotal(d.total) } }).catch(() => {}).finally(() => { if (alive) setLoading(false) }); return () => { alive = false } }, [page])
  return <div className="page-stack"><SectionHeader eyebrow="SEGURIDAD Y TRAZABILIDAD" title="Auditoría de administración" text="Cada cambio sensible se registra con actor, objetivo, motivo y valores anteriores y nuevos." /><div className="panel-card table-panel"><div className="table-scroll"><table><thead><tr><th>ACCIÓN</th><th>OBJETIVO</th><th>ADMINISTRADOR</th><th>FECHA</th></tr></thead><tbody>{loading ? <tr><td colSpan={4}><Spinner /></td></tr> : items.map(item => <tr key={item.id}><td><div className="audit-action"><span className="audit-icon"><ShieldCheck size={15} /></span><div><b>{humanAction(item.action)}</b><small>{item.reason || 'Sin motivo añadido'}</small></div></div></td><td><code>{item.target_type || 'Sistema'} · {item.target_id || '—'}</code></td><td><span className="mono-muted">{item.actor_auth_id}</span></td><td className="date-cell">{formatDate(item.created_at)}</td></tr>)}{!loading && !items.length && <tr><td colSpan={4}><EmptyState icon={Activity} title="Aún no hay auditoría" text="Las próximas acciones administrativas aparecerán en este historial." /></td></tr>}</tbody></table></div><Pager page={page} total={total} perPage={30} onChange={setPage} /></div></div>
}
function humanAction(action: string) { return (action || 'Acción').replaceAll('.', ' · ').replaceAll('_', ' ').replace(/^./, (x: string) => x.toUpperCase()) }

function Modal({ title, children, onClose, wide = false }: { title: string; children: ReactNode; onClose: () => void; wide?: boolean }) {
  useEffect(() => { const handler = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }; window.addEventListener('keydown', handler); return () => window.removeEventListener('keydown', handler) }, [onClose])
  return <AnimatePresence><motion.div className="modal-backdrop" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}><motion.div className={`modal-card ${wide ? 'modal-wide' : ''}`} initial={{ opacity: 0, y: 18, scale: .985 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 12, scale: .985 }} transition={{ duration: .2 }}><div className="modal-head"><b>{title}</b><button className="icon-btn" onClick={onClose}><X size={18} /></button></div>{children}</motion.div></motion.div></AnimatePresence>
}

export default App;
