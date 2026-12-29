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

  const title = pageTitles[activePage] ?? pageTitles.overview
  const activeNav = navGroups.flatMap(group => group.items).find(item => item.id === activePage)
  const navigate = (page: string) => { setActivePage(page); setMobileNav(false) }
  const runRefresh = () => { setRefreshKey(x => x + 1); void refreshOverview() }

  return <div className={`app-shell ${collapsed ? 'sidebar-collapsed' : ''}`}>
    <aside className={`sidebar ${mobileNav ? 'mobile-open' : ''}`}>
      <div className="sidebar-brand"><div className="brand-mark">D<span>.</span></div>{!collapsed && <div className="brand-word"><b>duper<span>control</span></b><small>ADMIN CONSOLE</small></div>}</div>
      <div className="workspace-chip"><span className="workspace-dot" />{!collapsed && <><span>Plataforma Duper</span><ChevronDown size={14} /></>}</div>
      <nav className="side-nav">{navGroups.map(group => <div className="nav-group" key={group.label}>{!collapsed && <div className="nav-label">{group.label}</div>}{group.items.map(item => <button key={item.id} title={collapsed ? item.label : undefined} onClick={() => navigate(item.id)} className={`nav-item ${activePage === item.id ? 'active' : ''}`}><item.icon size={18} strokeWidth={1.8} />{!collapsed && <span>{item.label}</span>}{!collapsed && item.id === 'reports' && overview?.counts.openReports ? <i className="nav-count">{overview.counts.openReports}</i> : null}</button>)}</div>)}</nav>
      <div className="sidebar-bottom"><div className="system-status"><span className="pulse-dot" />{!collapsed && <span>Servicios conectados</span>}</div><div className="owner-mini"><Avatar name={ownerEmail} size="sm" />{!collapsed && <div><b>{ownerEmail || 'Propietario'}</b><small>Dueño de Duper</small></div>}</div><button className="collapse-btn" onClick={() => setCollapsed(x => !x)} title="Contraer menú">{collapsed ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}</button></div>
    </aside>
    {mobileNav && <button className="mobile-backdrop" aria-label="Cerrar menú" onClick={() => setMobileNav(false)} />}
    <main className="main-area">
      <header className="topbar"><div className="topbar-left"><button className="mobile-menu-btn icon-btn" onClick={() => setMobileNav(true)}><Menu size={20} /></button><div className="breadcrumbs"><span>Control</span><ChevronRight size={14} /><b>{activeNav?.label ?? 'Resumen'}</b></div></div><div className="topbar-right"><span className="live-indicator"><i /> SISTEMA ACTIVO</span><span className="topbar-divider" /><span className="refresh-label">{lastRefresh ? `Actualizado ${lastRefresh.toLocaleTimeString('es', { hour: '2-digit', minute: '2-digit' })}` : 'Sin actualizar'}</span><button className="icon-btn" onClick={runRefresh} title="Actualizar datos"><RefreshCw size={17} className={overviewBusy ? 'spin' : ''} /></button><button className="profile-top" onClick={logout}><Avatar name={ownerEmail} size="sm" /><span>{ownerEmail}</span><LogOut size={15} /></button></div></header>
      <div className="page-content"><div className="page-heading"><div><div className="eyebrow">DUPER / ADMINISTRACIÓN</div><h1>{title.title}</h1><p>{title.subtitle}</p></div>{activePage === 'overview' && <button className="primary-btn" onClick={runRefresh}><RefreshCw size={16} /> Actualizar datos</button>}</div>
        <AnimatePresence mode="wait"><motion.div key={activePage} className="page-transition" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -5 }} transition={{ duration: .18 }}>
          {activePage === 'overview' && <OverviewPage data={overview} busy={overviewBusy} onNavigate={navigate} onRefresh={runRefresh} />}
          {activePage === 'users' && <UsersPage notify={notify} />}
          {activePage === 'servers' && <ServersPage notify={notify} />}
          {activePage === 'reports' && <ReportsPage notify={notify} onOpenUser={() => navigate('users')} />}
          {activePage === 'accounts' && <AccountsPage notify={notify} />}
          {activePage === 'files' && <FilesPage notify={notify} />}
          {activePage === 'database' && <DatabasePage data={overview} onRefresh={runRefresh} />}
          {activePage === 'audit' && <AuditPage />}
        </motion.div></AnimatePresence>
      </div>
      <footer className="app-footer"><span>Duper Control <b>v1.0</b></span><span>Centro privado de administración <i>•</i> Datos protegidos</span></footer>
    </main>
    <Toasts items={toasts} dismiss={id => setToasts(prev => prev.filter(x => x.id !== id))} />
  </div>
}

function friendlyError(error: unknown): string {
  const code = error instanceof Error ? error.message : String(error)
  const map: Record<string, string> = {
    OWNER_ACCESS_REQUIRED: 'Esta cuenta no está en la lista de Dueños autorizados.',
    MFA_REQUIRED: 'Verifica tu segundo factor para continuar.', MFA_NOT_VERIFIED: 'El código no pudo verificarse. Comprueba la hora y vuelve a intentarlo.',
    OWNER_ACCOUNT_PROTECTED: 'No puedes suspender la cuenta de un Dueño desde esta consola.',
    INVALID_ORIGIN: 'Origen no autorizado para esta consola.', ORIGIN_NOT_ALLOWED: 'La dirección de esta web no está autorizada.',
    AUTH_ACCOUNT_UNAVAILABLE: 'No se pudo consultar la cuenta de autenticación.',
    OWNER_BOOTSTRAP_REQUIRED: 'Primero registra esta cuenta existente como Dueño en el SQL de configuración.',
    REPORT_NOT_FOUND: 'El reporte ya no existe.', USER_NOT_FOUND: 'No se encontró ese usuario.', SERVER_NOT_FOUND: 'No se encontró ese servidor.',
    FILE_IN_USE: 'El archivo todavía está referenciado y no se puede borrar.', FILE_NOT_FOUND: 'El archivo ya no existe.',
    MANAGEMENT_API_NOT_CONFIGURED: 'Conecta el token de lectura de Supabase Management API para ver el disco asignado.',
    PASSWORD_RESET_SENT: 'Se envió el correo de recuperación, si la dirección está registrada.',
  }
  return map[code] ?? code.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase())
}

function MetricCard({ label, value, helper, icon: Icon, tone = 'blue' }: { label: string; value: string | number; helper?: string; icon: LucideIcon; tone?: 'blue' | 'purple' | 'green' | 'amber' }) {
  return <div className="metric-card"><div className={`metric-icon tone-${tone}`}><Icon size={19} /></div><div className="metric-label">{label}</div><div className="metric-value">{value}</div>{helper && <div className="metric-helper">{helper}</div>}</div>
}

function OverviewPage({ data, busy, onNavigate, onRefresh }: { data: Overview | null; busy: boolean; onNavigate: (page: string) => void; onRefresh: () => void }) {
  if (!data && busy) return <div className="panel-card"><Spinner label="Cargando métricas de la plataforma…" /></div>
  if (!data) return <div className="panel-card"><EmptyState icon={Gauge} title="Aún no hay métricas" text="Comprueba la conexión y actualiza el resumen." /><div className="center-actions"><button className="primary-btn" onClick={onRefresh}><RefreshCw size={16} /> Reintentar</button></div></div>
  const db = data.database ?? {}
  const cards = [
    { label: 'Usuarios registrados', value: Number(data.counts.users ?? 0).toLocaleString('es'), helper: 'Cuentas en Duper', icon: Users, tone: 'blue' as const },
    { label: 'Servidores', value: Number(data.counts.servers ?? 0).toLocaleString('es'), helper: 'Comunidades creadas', icon: Server, tone: 'purple' as const },
    { label: 'Mensajes', value: Number(data.counts.messages ?? 0).toLocaleString('es'), helper: 'Mensajes almacenados', icon: MessageSquareText, tone: 'green' as const },
    { label: 'Reportes abiertos', value: Number(data.counts.openReports ?? 0).toLocaleString('es'), helper: `${data.counts.reports ?? 0} reportes en total`, icon: ShieldAlert, tone: 'amber' as const },
  ]
  return <div className="dashboard-grid">
    <div className="metric-grid">{cards.map(card => <MetricCard key={card.label} {...card} />)}</div>
    <div className="overview-columns"><section className="panel-card"><div className="panel-head"><div><h3>Salud de la infraestructura</h3><p>Lecturas del proyecto conectado</p></div><StatusPill tone="success">Operativo</StatusPill></div>
      <div className="infra-list">
        <div className="infra-row"><span className="infra-icon"><Database size={17} /></span><div className="infra-info"><b>Base de datos PostgreSQL</b><small>Tamaño lógico actual</small></div><strong>{formatBytes(db.databaseBytes)}</strong></div>
        <div className="infra-row"><span className="infra-icon"><HardDrive size={17} /></span><div className="infra-info"><b>Storage · duper-files</b><small>{Number(db.storageFileCount ?? 0).toLocaleString('es')} archivos registrados</small></div><strong>{formatBytes(db.storageBytes)}</strong></div>
        <div className="infra-row"><span className="infra-icon"><Activity size={17} /></span><div className="infra-info"><b>Conexiones PostgreSQL</b><small>Actuales / máximo configurado</small></div><strong>{db.activeConnections ?? '—'} / {db.maxConnections ?? '—'}</strong></div>
        <div className="infra-row"><span className="infra-icon"><Zap size={17} /></span><div className="infra-info"><b>Tiempo de consulta SQL</b><small>Latencia de lectura de métricas</small></div><strong>{data.databaseLatencyMs ?? '—'} ms</strong></div>
      </div>
      <div className="panel-foot"><span>Datos de Postgres muestreados al solicitar métricas</span><button className="text-btn" onClick={() => onNavigate('database')}>Ver infraestructura <ArrowUpRight size={15} /></button></div>
    </section>
    <section className="panel-card"><div className="panel-head"><div><h3>Centro de moderación</h3><p>Actividad y accesos rápidos</p></div><ShieldCheck size={19} className="muted-icon" /></div>
      <div className="moderation-stats"><div><span className="moderation-number">{data.counts.openReports ?? 0}</span><span>Por revisar</span></div><div><span className="moderation-number">{data.counts.activeSessions ?? 0}</span><span>Sesiones recientes</span></div></div>
      <div className="quick-links"><button onClick={() => onNavigate('reports')}><span className="quick-icon"><ShieldAlert size={17} /></span><span><b>Revisar reportes</b><small>Ver avisos enviados desde la APK</small></span><ChevronRight size={17} /></button><button onClick={() => onNavigate('users')}><span className="quick-icon"><Users size={17} /></span><span><b>Administrar usuarios</b><small>Perfiles, cuentas y sanciones</small></span><ChevronRight size={17} /></button><button onClick={() => onNavigate('servers')}><span className="quick-icon"><Server size={17} /></span><span><b>Gestionar servidores</b><small>Miembros, roles y canales</small></span><ChevronRight size={17} /></button></div>
    </section></div>
    <div className="overview-bottom"><section className="panel-card"><div className="panel-head"><div><h3>Distribución de datos</h3><p>Recuentos estimados por tabla</p></div><Database size={18} className="muted-icon" /></div><div className="table-rows">{Object.entries(db.tableRowsEstimate ?? {}).sort((a,b) => Number(b[1])-Number(a[1])).slice(0,7).map(([name,count]) => <div className="table-row-bar" key={name}><span>{name}</span><div className="mini-track"><i style={{ width: `${Math.max(1, Math.round(Number(count) / Math.max(1,...Object.values(db.tableRowsEstimate ?? {}).map(Number)) * 100))}%` }} /></div><b>{Number(count).toLocaleString('es')}</b></div>)}</div></section>
      <section className="panel-card"><div className="panel-head"><div><h3>Información del muestreo</h3><p>Cuándo y cómo se obtuvieron los datos</p></div><Clock3 size={18} className="muted-icon" /></div><div className="sample-details"><div><span>Última lectura</span><b>{formatDate(data.sampledAt)}</b></div><div><span>RTT desde esta consola</span><b>{data.clientRttMs ?? '—'} ms</b></div><div><span>Archivos en Storage</span><b>{Number(db.bucketObjectCount ?? 0).toLocaleString('es')}</b></div></div><div className="info-hint"><AlertCircle size={15} /> La cuota del plan y el disco disponible se consultan por la API de plataforma. Requieren un token de lectura adicional.</div></section></div>
  </div>
}
