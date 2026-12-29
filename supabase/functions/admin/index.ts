import { createClient, type SupabaseClient } from 'npm:@supabase/supabase-js@2.45.4'

const SUPABASE_URL = Deno.env.get('SUPABASE_URL') ?? ''
const SUPABASE_ANON_KEY = Deno.env.get('SUPABASE_ANON_KEY') ?? ''
const SUPABASE_SERVICE_ROLE_KEY = Deno.env.get('SUPABASE_SERVICE_ROLE_KEY') ?? ''
const ADMIN_ORIGIN = Deno.env.get('DUPER_ADMIN_ALLOWED_ORIGIN') ?? ''
const SUPABASE_MANAGEMENT_API_TOKEN = Deno.env.get('SUPABASE_MANAGEMENT_API_TOKEN') ?? ''
const BUCKET = 'duper-files'
let diskUsageCache: { expiresAt: number; value: Record<string, unknown> } | null = null
let platformMetricsCache: { expiresAt: number; value: Record<string, unknown> } | null = null

const corsHeaders = (origin: string | null): Record<string, string> => {
  const allowed = ADMIN_ORIGIN && origin === ADMIN_ORIGIN ? ADMIN_ORIGIN : 'null'
  return {
    'access-control-allow-origin': allowed,
    'access-control-allow-headers': 'authorization, apikey, content-type, x-client-info',
    'access-control-allow-methods': 'POST, OPTIONS',
    'vary': 'Origin',
  }
}
const json = (body: unknown, status = 200, origin: string | null = null) => new Response(
  JSON.stringify(body),
  {
    status,
    headers: {
      ...corsHeaders(origin),
      'content-type': 'application/json; charset=utf-8',
      'cache-control': 'no-store, max-age=0',
      'pragma': 'no-cache',
      'x-content-type-options': 'nosniff',
    },
  },
)
const fail = (code: string, status = 400, origin: string | null = null) => json({ error: code }, status, origin)
const adminDb = createClient(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, {
  auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
})
const nowIso = () => new Date().toISOString()
const clampInt = (value: unknown, fallback: number, min: number, max: number) => {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? Math.min(max, Math.max(min, Math.trunc(parsed))) : fallback
}
const safeText = (value: unknown, max = 500) => typeof value === 'string' ? value.trim().slice(0, max) : ''
const asObject = (value: unknown): Record<string, unknown> | null =>
  value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null

async function authorize(req: Request, action: string) {
  const header = req.headers.get('authorization') ?? ''
  const token = header.startsWith('Bearer ') ? header.slice(7) : ''
  if (!token) throw new AdminError('UNAUTHORIZED', 401)

  const userClient = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
    global: { headers: { Authorization: `Bearer ${token}` } },
    auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
  })
  const { data: userData, error: userError } = await userClient.auth.getUser(token)
  if (userError || !userData.user) throw new AdminError('UNAUTHORIZED', 401)

  const { data: owner, error: ownerError } = await adminDb
    .from('duper_admin_owners')
    .select('auth_user_id,is_active')
    .eq('auth_user_id', userData.user.id)
    .eq('is_active', true)
    .maybeSingle()
  if (ownerError) {
    console.error('Duper admin owner lookup failed', ownerError.message)
    throw new AdminError('ADMIN_SETUP_REQUIRED', 503)
  }
  if (!owner) throw new AdminError('NOT_AN_ADMIN_OWNER', 403)

  // getUser(token) above validates the JWT signature with Supabase Auth.
  // Read the signed AAL claim from that already-validated token; older supabase-js
  // versions do not accept a JWT argument in getAuthenticatorAssuranceLevel().
  let claims: Record<string, unknown> = {}
  try {
    const payload = token.split('.')[1]
    if (payload) {
      const normalized = payload.replace(/-/g, '+').replace(/_/g, '/')
      claims = JSON.parse(atob(normalized.padEnd(Math.ceil(normalized.length / 4) * 4, '=')))
    }
  } catch {
    claims = {}
  }
  const currentLevel = claims.aal === 'aal2' ? 'aal2' : 'aal1'
  if (action !== 'status' && currentLevel !== 'aal2') {
    throw new AdminError('MFA_REQUIRED', 403)
  }
  return { actor: userData.user, currentLevel, nextLevel: currentLevel === 'aal1' ? 'aal2' : 'aal2' }
}

class AdminError extends Error {
  status: number
  constructor(message: string, status = 400) { super(message); this.status = status }
}

async function audit(
  actorId: string,
  action: string,
  targetType: string | null,
  targetId: string | null,
  reason: string | null,
  beforeData: unknown,
  afterData: unknown,
  metadata: Record<string, unknown> = {},
) {
  const { error } = await adminDb.from('duper_admin_audit').insert({
    actor_auth_id: actorId,
    action,
    target_type: targetType,
    target_id: targetId,
    reason,
    before_data: beforeData ?? null,
    after_data: afterData ?? null,
    metadata,
  })
  if (error) {
    console.error('Duper admin audit insert failed', error.message)
    throw new AdminError('AUDIT_WRITE_FAILED', 500)
  }
}

async function countRows(table: string, filter?: (query: any) => any) {
  let query = adminDb.from(table).select('*', { count: 'exact', head: true })
  if (filter) query = filter(query)
  const { count, error } = await query
  if (error) throw new AdminError('METRICS_UNAVAILABLE', 503)
  return count ?? 0
}

async function signedMediaUrls(fileIds: Array<string | null | undefined>) {
  const ids = [...new Set(fileIds.filter((id): id is string => typeof id === 'string' && id.length > 0))]
  if (!ids.length) return new Map<string, string>()
  const { data, error } = await adminDb.from('st_files').select('id,object_path').in('id', ids)
  if (error) return new Map<string, string>()
  const signed = await Promise.all((data ?? []).map(async (file: any) => {
    const { data: link } = await adminDb.storage.from(BUCKET).createSignedUrl(file.object_path, 600)
    return link?.signedUrl ? [file.id, link.signedUrl] as const : null
  }))
  return new Map(signed.filter(Boolean) as Array<readonly [string, string]>)
}

async function getPlatformDiskUsage() {
  if (!SUPABASE_MANAGEMENT_API_TOKEN) return { configured: false, available: false }
  if (diskUsageCache && diskUsageCache.expiresAt > Date.now()) return diskUsageCache.value
  let projectRef = ''
  try { projectRef = new URL(SUPABASE_URL).hostname.split('.')[0] ?? '' } catch { /* invalid project URL is handled as unavailable */ }
  if (!projectRef) return { configured: true, available: false, error: 'PROJECT_REF_UNAVAILABLE' }
  try {
    const response = await fetch(`https://api.supabase.com/v1/projects/${encodeURIComponent(projectRef)}/config/disk/util`, {
      headers: { authorization: `Bearer ${SUPABASE_MANAGEMENT_API_TOKEN}`, accept: 'application/json' },
      signal: AbortSignal.timeout(5000),
    })
    if (!response.ok) return { configured: true, available: false, error: response.status === 401 || response.status === 403 ? 'MANAGEMENT_API_PERMISSION_REQUIRED' : `MANAGEMENT_API_${response.status}` }
    const payload = await response.json()
    const metrics = payload?.metrics ?? {}
    const totalBytes = Number(metrics.fs_size_bytes)
    const usedBytes = Number(metrics.fs_used_bytes)
    const availableBytes = Number(metrics.fs_avail_bytes)
    if (![totalBytes, usedBytes, availableBytes].every(Number.isFinite)) return { configured: true, available: false, error: 'INVALID_DISK_METRICS' }
    const value = {
      configured: true,
      available: true,
      totalBytes,
      usedBytes,
      availableBytes,
      usedPercent: totalBytes > 0 ? Math.round((usedBytes / totalBytes) * 1000) / 10 : 0,
      sampledAt: payload.timestamp ?? nowIso(),
    }
    diskUsageCache = { expiresAt: Date.now() + 60_000, value }
    return value
  } catch (error) {
    console.warn('Supabase disk utilization lookup unavailable', error instanceof Error ? error.name : 'unknown')
    return { configured: true, available: false, error: 'MANAGEMENT_API_UNAVAILABLE' }
  }
}

function parsePrometheusMetrics(source: string) {
  const rows: Array<{ name: string; labels: string; value: number | string }> = []
  for (const line of source.split(/\r?\n/)) {
    const trimmed = line.trim()
    if (!trimmed || trimmed.startsWith('#')) continue
    const match = trimmed.match(/^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{[^}]*\})?\s+([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|NaN|[+-]?Inf)(?:\s+\d+)?$/)
    if (!match) continue
    const numeric = Number(match[3])
    rows.push({ name: match[1], labels: match[2] ?? '', value: Number.isFinite(numeric) ? numeric : match[3] })
    if (rows.length >= 5000) break
  }
  return rows
}

async function getPlatformMetrics() {
  if (!SUPABASE_MANAGEMENT_API_TOKEN) return { configured: false, available: false, requiredPermission: 'logs_read' }
  if (platformMetricsCache && platformMetricsCache.expiresAt > Date.now()) return platformMetricsCache.value
  let projectRef = ''
  try { projectRef = new URL(SUPABASE_URL).hostname.split('.')[0] ?? '' } catch { /* invalid project URL */ }
  if (!projectRef) return { configured: true, available: false, error: 'PROJECT_REF_UNAVAILABLE' }
  try {
    const response = await fetch(`https://api.supabase.com/v1/projects/${encodeURIComponent(projectRef)}/analytics/metrics`, {
      headers: { authorization: `Bearer ${SUPABASE_MANAGEMENT_API_TOKEN}`, accept: 'text/plain' },
      signal: AbortSignal.timeout(7000),
    })
    if (!response.ok) return { configured: true, available: false, error: response.status === 401 || response.status === 403 ? 'MANAGEMENT_API_LOGS_PERMISSION_REQUIRED' : `METRICS_API_${response.status}` }
    const text = (await response.text()).slice(0, 1_000_000)
    const series = parsePrometheusMetrics(text)
    const value = { configured: true, available: series.length > 0, series, seriesCount: series.length, truncated: text.length >= 1_000_000, sampledAt: nowIso() }
    platformMetricsCache = { expiresAt: Date.now() + 60_000, value }
    return value
  } catch (error) {
    console.warn('Supabase Prometheus metrics lookup unavailable', error instanceof Error ? error.name : 'unknown')
    return { configured: true, available: false, error: 'METRICS_API_UNAVAILABLE' }
  }
}

async function overview(actorId: string) {
  const since = new Date(Date.now() - 90_000).toISOString()
  const diskPromise = getPlatformDiskUsage()
  const platformMetricsPromise = getPlatformMetrics()
  const metricsPromise = (async () => {
    const started = performance.now()
    const result = await adminDb.rpc('duper_admin_metrics')
    return { ...result, latencyMs: Math.round((performance.now() - started) * 10) / 10 }
  })()
  const [users, servers, members, messages, reports, activeSessions, closedReports, metricsResult, platformDisk, platformMetrics] = await Promise.all([
    countRows('st_users'), countRows('st_servers'), countRows('st_members'),
    countRows('st_messages'), countRows('st_reports'),
    countRows('st_sessions', q => q.gte('last_active_at', since)),
    countRows('duper_admin_report_state', q => q.in('status', ['resolved', 'dismissed'])),
    metricsPromise,
    diskPromise,
    platformMetricsPromise,
  ])
  if (metricsResult.error) {
    console.error('Duper admin metrics RPC unavailable', metricsResult.error.message)
    throw new AdminError('ADMIN_SETUP_REQUIRED', 503)
  }
  const openReports = Math.max(0, reports - closedReports)
  const { data: latestAudit } = await adminDb.from('duper_admin_audit')
    .select('id,action,target_type,target_id,created_at,actor_auth_id')
    .order('created_at', { ascending: false }).limit(8)
  return {
    counts: { users, servers, members, messages, reports, openReports, activeSessions },
    database: { ...(metricsResult.data ?? {}), platform_disk: platformDisk, platform_metrics: platformMetrics },
    databaseLatencyMs: metricsResult.latencyMs,
    recentActivity: latestAudit ?? [],
    sampledAt: nowIso(),
    refreshSeconds: 15,
  }
}

async function listUsers(args: Record<string, unknown>) {
  const page = clampInt(args.page, 1, 1, 100000)
  const perPage = clampInt(args.perPage, 25, 1, 100)
  const search = safeText(args.search, 120)
  let query = adminDb.from('st_users')
    .select('id,auth_id,username,discriminator,display_name,pronouns,avatar_id,status,profile,flags,badges,privileged,bot,email,created_at', { count: 'exact' })
    .order('created_at', { ascending: false })
    .range((page - 1) * perPage, page * perPage - 1)
  if (search) query = query.or(`username.ilike.%${search.replace(/[(),]/g, '')}%,display_name.ilike.%${search.replace(/[(),]/g, '')}%,email.ilike.%${search.replace(/[(),]/g, '')}%,id.eq.${search}`)
  const { data, count, error } = await query
  if (error) throw new AdminError('USERS_UNAVAILABLE', 503)
  const ids = (data ?? []).map((u: any) => u.auth_id).filter(Boolean)
  const authUsers = await Promise.all(ids.map(async (id: string) => {
    const { data: result, error: authError } = await adminDb.auth.admin.getUserById(id)
    if (authError) throw new AdminError('AUTH_ACCOUNT_UNAVAILABLE', 503)
    const u = result.user
    return u ? [id, {
      email: u.email ?? null,
      confirmed: !!u.email_confirmed_at,
      lastSignInAt: u.last_sign_in_at ?? null,
      bannedUntil: (u as any).banned_until ?? null,
      providers: u.app_metadata?.providers ?? [],
    }] : [id, null]
  }))
  const authById = new Map(authUsers as [string, any][])
  const media = await signedMediaUrls((data ?? []).map((u: any) => u.avatar_id))
  return {
    items: (data ?? []).map((u: any) => ({ ...u, avatarUrl: media.get(u.avatar_id) ?? null, account: authById.get(u.auth_id) ?? { email: u.email ?? null } })),
    page, perPage, total: count ?? 0,
  }
}

async function getUserDetail(id: string) {
  const { data: user, error } = await adminDb.from('st_users').select('*').eq('id', id).maybeSingle()
  if (error || !user) throw new AdminError('USER_NOT_FOUND', 404)
  const authResult = user.auth_id ? await adminDb.auth.admin.getUserById(user.auth_id) : null
  if (authResult?.error) throw new AdminError('AUTH_ACCOUNT_UNAVAILABLE', 503)
  const authUser = authResult?.data.user ?? null
  const [memberships, sessions, reportRows] = await Promise.all([
    adminDb.from('st_members').select('server_id,joined_at,nickname,pronouns,roles,timeout_until').eq('user_id', id).order('joined_at', { ascending: false }).limit(100),
    user.auth_id ? adminDb.from('st_sessions').select('id,name,created_at,last_active_at').eq('auth_id', user.auth_id).order('last_active_at', { ascending: false }).limit(50) : Promise.resolve({ data: [] }),
    adminDb.from('st_reports').select('id,report_type,target_id,report_reason,created_at').eq('reporter_id', id).order('created_at', { ascending: false }).limit(50),
  ])
  const serverIds = (memberships.data ?? []).map((m: any) => m.server_id)
  const serverLookup = serverIds.length
    ? await adminDb.from('st_servers').select('id,name,icon_id').in('id', serverIds)
    : { data: [] }
  const serverMap = new Map((serverLookup.data ?? []).map((s: any) => [s.id, s]))
  const media = await signedMediaUrls([user.avatar_id])
  const identities = (authUser?.identities ?? []).map((identity: any) => ({
    provider: identity.provider,
    identityId: identity.identity_id,
    createdAt: identity.created_at,
    lastSignInAt: identity.last_sign_in_at ?? null,
    email: identity.identity_data?.email ?? null,
    displayName: identity.identity_data?.full_name ?? identity.identity_data?.name ?? null,
    username: identity.identity_data?.preferred_username ?? identity.identity_data?.user_name ?? null,
    picture: identity.identity_data?.picture ?? null,
  }))
  return {
    user: { ...user, avatarUrl: media.get(user.avatar_id) ?? null },
    account: authUser ? {
      id: authUser.id,
      email: authUser.email ?? null,
      emailConfirmedAt: authUser.email_confirmed_at ?? null,
      createdAt: authUser.created_at,
      lastSignInAt: authUser.last_sign_in_at ?? null,
      providers: authUser.app_metadata?.providers ?? [],
      identities,
      bannedUntil: (authUser as any).banned_until ?? null,
      isAnonymous: authUser.is_anonymous ?? false,
      phone: authUser.phone ?? null,
      phoneConfirmedAt: authUser.phone_confirmed_at ?? null,
      userMetadata: {
        full_name: authUser.user_metadata?.full_name ?? authUser.user_metadata?.name ?? null,
        avatar_url: authUser.user_metadata?.avatar_url ?? authUser.user_metadata?.picture ?? null,
        preferred_username: authUser.user_metadata?.preferred_username ?? null,
      },
    } : null,
    memberships: (memberships.data ?? []).map((m: any) => ({ ...m, server: serverMap.get(m.server_id) ?? null })),
    sessions: sessions.data ?? [],
    reportsFiled: reportRows.data ?? [],
  }
}

async function updateUser(actorId: string, id: string, patch: unknown, reason: string | null) {
  const requested = asObject(patch)
  if (!requested) throw new AdminError('INVALID_PATCH')
  const allowed = ['username', 'discriminator', 'display_name', 'pronouns', 'status', 'profile', 'flags', 'badges', 'privileged', 'bot']
  const update: Record<string, unknown> = {}
  for (const key of allowed) {
    if (!(key in requested)) continue
    const value = requested[key]
    if (['username', 'discriminator', 'display_name', 'pronouns'].includes(key)) {
      if (typeof value !== 'string' || value.length > 120) throw new AdminError('INVALID_FIELD')
    } else if (['status', 'profile', 'bot'].includes(key)) {
      if (value !== null && !asObject(value)) throw new AdminError('INVALID_FIELD')
    } else if (['flags', 'badges'].includes(key)) {
      if (!Number.isSafeInteger(value) || Number(value) < 0) throw new AdminError('INVALID_FIELD')
    } else if (key === 'privileged' && typeof value !== 'boolean') throw new AdminError('INVALID_FIELD')
    update[key] = value
  }
  if (!Object.keys(update).length) throw new AdminError('NO_CHANGES')
  const { data: before, error: findError } = await adminDb.from('st_users').select('*').eq('id', id).maybeSingle()
  if (findError || !before) throw new AdminError('USER_NOT_FOUND', 404)
  const { data: after, error } = await adminDb.from('st_users').update(update).eq('id', id).select('*').single()
  if (error) throw new AdminError('USER_UPDATE_FAILED', 500)
  await audit(actorId, 'user.profile.update', 'user', id, reason, before, after)
  return after
}

async function setGlobalBan(actorId: string, id: string, banned: boolean, duration: string, reason: string | null) {
  const { data: user, error } = await adminDb.from('st_users').select('id,auth_id,username,email').eq('id', id).maybeSingle()
  if (error || !user?.auth_id) throw new AdminError('USER_NOT_FOUND', 404)
  const { data: protectedOwner } = await adminDb.from('duper_admin_owners').select('is_active').eq('auth_user_id', user.auth_id).maybeSingle()
  if (banned && protectedOwner?.is_active) throw new AdminError('OWNER_ACCOUNT_PROTECTED', 409)
  const authBefore = await adminDb.auth.admin.getUserById(user.auth_id)
  if (authBefore.error || !authBefore.data.user) throw new AdminError('AUTH_ACCOUNT_UNAVAILABLE', 503)
  const banDuration = banned ? duration : 'none'
  const { error: authError } = await adminDb.auth.admin.updateUserById(user.auth_id, { ban_duration: banDuration })
  if (authError) throw new AdminError('BAN_UPDATE_FAILED', 500)
  let revokedSessions = 0
  if (banned) {
    const { data: removed, error: sessionError } = await adminDb.from('st_sessions')
      .delete().eq('auth_id', user.auth_id).select('id')
    if (sessionError) throw new AdminError('SESSION_REVOCATION_FAILED', 500)
    revokedSessions = removed?.length ?? 0
  }
  await audit(actorId, banned ? 'user.global_ban' : 'user.global_unban', 'user', id, reason,
    { bannedUntil: (authBefore.data.user as any).banned_until ?? null },
    { banned, banDuration: banned ? banDuration : 'none', revokedSessions })
  return { success: true, banned, revokedSessions }
}

async function listServers(args: Record<string, unknown>) {
  const page = clampInt(args.page, 1, 1, 100000)
  const perPage = clampInt(args.perPage, 25, 1, 100)
  const search = safeText(args.search, 120)
  let query = adminDb.from('st_servers')
    .select('id,owner_id,name,description,icon_id,banner_id,created_at,flags,analytics,discoverable,nsfw,discovery_category,discovery_tags,member_count', { count: 'exact' })
    .order('created_at', { ascending: false }).range((page - 1) * perPage, page * perPage - 1)
  if (search) query = query.or(`name.ilike.%${search.replace(/[(),]/g, '')}%,id.eq.${search}`)
  const { data, count, error } = await query
  if (error) throw new AdminError('SERVERS_UNAVAILABLE', 503)
  const ownerIds = [...new Set((data ?? []).map((s: any) => s.owner_id).filter(Boolean))]
  const owners = ownerIds.length ? await adminDb.from('st_users').select('id,username,display_name,avatar_id').in('id', ownerIds) : { data: [] }
  const ownerMap = new Map((owners.data ?? []).map((u: any) => [u.id, u]))
  const media = await signedMediaUrls((data ?? []).map((s: any) => s.icon_id))
  return { items: (data ?? []).map((s: any) => ({ ...s, iconUrl: media.get(s.icon_id) ?? null, owner: ownerMap.get(s.owner_id) ?? null })), page, perPage, total: count ?? 0 }
}

async function getServerDetail(id: string) {
  const { data: server, error } = await adminDb.from('st_servers').select('*').eq('id', id).maybeSingle()
  if (error || !server) throw new AdminError('SERVER_NOT_FOUND', 404)
  const [members, channels, bans] = await Promise.all([
    adminDb.from('st_members').select('user_id,joined_at,nickname,roles,timeout_until').eq('server_id', id).order('joined_at', { ascending: false }).limit(100),
    adminDb.from('st_channels').select('id,channel_type,name,description,parent_id,created_at,archived,locked,nsfw').eq('server_id', id).order('created_at', { ascending: true }).limit(200),
    adminDb.from('st_bans').select('user_id,moderator_id,reason,created_at').eq('server_id', id).order('created_at', { ascending: false }).limit(100),
  ])
  const userIds = [...new Set([...(members.data ?? []).map((m: any) => m.user_id), ...(bans.data ?? []).map((b: any) => b.user_id)])]
  const users = userIds.length ? await adminDb.from('st_users').select('id,username,display_name,avatar_id,email').in('id', userIds) : { data: [] }
  const map = new Map((users.data ?? []).map((u: any) => [u.id, u]))
  const media = await signedMediaUrls([server.icon_id, server.banner_id, ...(users.data ?? []).map((u: any) => u.avatar_id)])
  return {
    server: { ...server, iconUrl: media.get(server.icon_id) ?? null, bannerUrl: media.get(server.banner_id) ?? null },
    members: (members.data ?? []).map((m: any) => { const user = map.get(m.user_id); return { ...m, user: user ? { ...user, avatarUrl: media.get(user.avatar_id) ?? null } : null } }),
    channels: channels.data ?? [],
    bans: (bans.data ?? []).map((b: any) => { const user = map.get(b.user_id); return { ...b, user: user ? { ...user, avatarUrl: media.get(user.avatar_id) ?? null } : null } }),
  }
}

async function updateServer(actorId: string, id: string, patch: unknown, reason: string | null) {
  const requested = asObject(patch)
  if (!requested) throw new AdminError('INVALID_PATCH')
  const allowed = ['name', 'description', 'owner_id', 'default_permissions', 'categories', 'roles', 'icon_id', 'banner_id', 'flags', 'analytics', 'discoverable', 'nsfw', 'discovery_category', 'discovery_tags']
  const update: Record<string, unknown> = {}
  for (const key of allowed) {
    if (!(key in requested)) continue
    const value = requested[key]
    if (['name', 'description', 'owner_id', 'icon_id', 'banner_id', 'discovery_category'].includes(key)) {
      if (value !== null && (typeof value !== 'string' || value.length > (key === 'description' ? 2000 : 255))) throw new AdminError('INVALID_FIELD')
    } else if (['categories', 'roles', 'discovery_tags'].includes(key)) {
      if (value !== null && typeof value !== 'object') throw new AdminError('INVALID_FIELD')
    } else if (key === 'default_permissions' || key === 'flags') {
      if (!Number.isSafeInteger(value)) throw new AdminError('INVALID_FIELD')
    } else if (['analytics', 'discoverable', 'nsfw'].includes(key) && typeof value !== 'boolean') throw new AdminError('INVALID_FIELD')
    update[key] = value
  }
  if (!Object.keys(update).length) throw new AdminError('NO_CHANGES')
  const { data: before, error: findError } = await adminDb.from('st_servers').select('*').eq('id', id).maybeSingle()
  if (findError || !before) throw new AdminError('SERVER_NOT_FOUND', 404)
  const { data: after, error } = await adminDb.from('st_servers').update(update).eq('id', id).select('*').single()
  if (error) throw new AdminError('SERVER_UPDATE_FAILED', 500)
  await audit(actorId, 'server.update', 'server', id, reason, before, after)
  return after
}

async function setServerMemberBan(actorId: string, serverId: string, userId: string, banned: boolean, reason: string | null) {
  const { data: server } = await adminDb.from('st_servers').select('id').eq('id', serverId).maybeSingle()
  const { data: user } = await adminDb.from('st_users').select('id').eq('id', userId).maybeSingle()
  if (!server || !user) throw new AdminError('TARGET_NOT_FOUND', 404)
  if (banned) {
    const { data: moderator } = await adminDb.from('st_users').select('id').eq('auth_id', actorId).maybeSingle()
    const { error } = await adminDb.from('st_bans').upsert({ server_id: serverId, user_id: userId, moderator_id: moderator?.id ?? null, reason }, { onConflict: 'server_id,user_id' })
    if (error) throw new AdminError('SERVER_BAN_FAILED', 500)
    const { error: memberError } = await adminDb.from('st_members').delete().eq('server_id', serverId).eq('user_id', userId)
    if (memberError) throw new AdminError('SERVER_MEMBER_REMOVAL_FAILED', 500)
  } else {
    const { error } = await adminDb.from('st_bans').delete().eq('server_id', serverId).eq('user_id', userId)
    if (error) throw new AdminError('SERVER_UNBAN_FAILED', 500)
  }
  await audit(actorId, banned ? 'server.member_ban' : 'server.member_unban', 'server_member', `${serverId}:${userId}`, reason, null, { serverId, userId, banned })
  return { success: true }
}

async function updateChannel(actorId: string, id: string, patch: unknown, reason: string | null) {
  const requested = asObject(patch)
  if (!requested) throw new AdminError('INVALID_PATCH')
  const allowed = ['name', 'description', 'permissions', 'default_permissions', 'role_permissions', 'slowmode', 'nsfw', 'active', 'parent_id', 'forum_tags', 'forum_tag_ids', 'forum_guidelines', 'forum_require_tag', 'forum_layout', 'forum_sort_order', 'forum_auto_archive_minutes', 'archived', 'locked', 'forum_pinned', 'default_reaction_emoji', 'forum_tag_setting']
  const update: Record<string, unknown> = {}
  for (const key of allowed) {
    if (!(key in requested)) continue
    const value = requested[key]
    if (['name', 'description', 'parent_id', 'forum_guidelines', 'forum_layout', 'forum_sort_order', 'default_reaction_emoji'].includes(key)) {
      if (value !== null && (typeof value !== 'string' || value.length > (key === 'description' || key === 'forum_guidelines' ? 4000 : 255))) throw new AdminError('INVALID_FIELD')
    } else if (['permissions', 'slowmode', 'forum_auto_archive_minutes'].includes(key)) {
      if (!Number.isSafeInteger(value) || Number(value) < 0) throw new AdminError('INVALID_FIELD')
    } else if (['default_permissions', 'role_permissions', 'forum_tags', 'forum_tag_ids'].includes(key)) {
      if (value !== null && typeof value !== 'object') throw new AdminError('INVALID_FIELD')
    } else if (['nsfw', 'active', 'forum_require_tag', 'archived', 'locked', 'forum_pinned'].includes(key) && typeof value !== 'boolean') throw new AdminError('INVALID_FIELD')
    update[key] = value
  }
  if (!Object.keys(update).length) throw new AdminError('NO_CHANGES')
  const { data: before, error: findError } = await adminDb.from('st_channels').select('*').eq('id', id).maybeSingle()
  if (findError || !before) throw new AdminError('CHANNEL_NOT_FOUND', 404)
  const { data: after, error } = await adminDb.from('st_channels').update(update).eq('id', id).select('*').single()
  if (error) throw new AdminError('CHANNEL_UPDATE_FAILED', 500)
  await audit(actorId, 'channel.update', 'channel', id, reason, before, after)
  return after
}

async function updateServerMember(actorId: string, serverId: string, userId: string, patch: unknown, reason: string | null) {
  const requested = asObject(patch)
  if (!requested) throw new AdminError('INVALID_PATCH')
  const allowed = ['nickname', 'pronouns', 'roles', 'timeout_until']
  const update: Record<string, unknown> = {}
  for (const key of allowed) {
    if (!(key in requested)) continue
    const value = requested[key]
    if (['nickname', 'pronouns'].includes(key)) {
      if (value !== null && (typeof value !== 'string' || value.length > 120)) throw new AdminError('INVALID_FIELD')
    } else if (key === 'roles') {
      if (!Array.isArray(value) || value.length > 100 || !value.every(x => typeof x === 'string' && x.length <= 128)) throw new AdminError('INVALID_FIELD')
    } else if (key === 'timeout_until') {
      if (value !== null && (typeof value !== 'string' || !Number.isFinite(Date.parse(value)))) throw new AdminError('INVALID_FIELD')
    }
    update[key] = value
  }
  if (!Object.keys(update).length) throw new AdminError('NO_CHANGES')
  const { data: server } = await adminDb.from('st_servers').select('roles').eq('id', serverId).maybeSingle()
  if (!server) throw new AdminError('SERVER_NOT_FOUND', 404)
  if (Array.isArray(update.roles)) {
    const knownRoleIds = new Set(Object.keys(server.roles ?? {}))
    if (update.roles.some((roleId: string) => !knownRoleIds.has(roleId))) throw new AdminError('UNKNOWN_SERVER_ROLE')
  }
  const { data: before, error: findError } = await adminDb.from('st_members').select('*').eq('server_id', serverId).eq('user_id', userId).maybeSingle()
  if (findError || !before) throw new AdminError('SERVER_MEMBER_NOT_FOUND', 404)
  const { data: after, error } = await adminDb.from('st_members').update(update).eq('server_id', serverId).eq('user_id', userId).select('*').single()
  if (error) throw new AdminError('SERVER_MEMBER_UPDATE_FAILED', 500)
  await audit(actorId, 'server.member.update', 'server_member', `${serverId}:${userId}`, reason, before, after)
  return after
}

async function listReports(args: Record<string, unknown>) {
  const page = clampInt(args.page, 1, 1, 100000)
  const perPage = clampInt(args.perPage, 25, 1, 100)
  const status = safeText(args.status, 20)
  let query = adminDb.from('duper_admin_reports')
    .select('id,reporter_id,report_type,target_id,report_reason,additional_context,created_at,status,resolution_note,updated_at,assigned_to', { count: 'exact' })
    .order('created_at', { ascending: false }).range((page - 1) * perPage, page * perPage - 1)
  if (status) query = query.eq('status', status)
  const { data, count, error } = await query
  if (error) throw new AdminError('REPORTS_UNAVAILABLE', 503)
  const rows = data ?? []
  const reporterIds = [...new Set(rows.map((r: any) => r.reporter_id).filter(Boolean))]
  const targetUsers = [...new Set(rows.filter((r: any) => /user|member/i.test(r.report_type)).map((r: any) => r.target_id))]
  const targetMessages = [...new Set(rows.filter((r: any) => /message/i.test(r.report_type)).map((r: any) => r.target_id))]
  const targetServers = [...new Set(rows.filter((r: any) => /server/i.test(r.report_type)).map((r: any) => r.target_id))]
  const [reporters, userTargets, messageTargets, serverTargets] = await Promise.all([
    reporterIds.length ? adminDb.from('st_users').select('id,username,display_name,avatar_id,email,created_at').in('id', reporterIds) : Promise.resolve({ data: [] }),
    targetUsers.length ? adminDb.from('st_users').select('id,username,display_name,email,avatar_id,created_at,flags,privileged').in('id', targetUsers) : Promise.resolve({ data: [] }),
    targetMessages.length ? adminDb.from('st_messages').select('id,author_id,channel_id,content,created_at,attachments').in('id', targetMessages) : Promise.resolve({ data: [] }),
    targetServers.length ? adminDb.from('st_servers').select('id,name,owner_id,member_count,created_at').in('id', targetServers) : Promise.resolve({ data: [] }),
  ])
  const targetIds = [
    ...(messageTargets.data ?? []).map((m: any) => m.author_id).filter(Boolean),
    ...(serverTargets.data ?? []).map((v: any) => v.owner_id).filter(Boolean),
  ]
  const authors = targetIds.length
    ? await adminDb.from('st_users').select('id,username,display_name,email,avatar_id').in('id', [...new Set(targetIds)])
    : { data: [] }
  const avatarMedia = await signedMediaUrls([...(reporters.data ?? []).map((u: any) => u.avatar_id), ...(userTargets.data ?? []).map((u: any) => u.avatar_id), ...(authors.data ?? []).map((u: any) => u.avatar_id)])
  const reporterMap = new Map((reporters.data ?? []).map((u: any) => [u.id, { ...u, avatarUrl: avatarMedia.get(u.avatar_id) ?? null }]))
  const authorMap = new Map((authors.data ?? []).map((u: any) => [u.id, { ...u, avatarUrl: avatarMedia.get(u.avatar_id) ?? null }]))
  const targetMap = new Map<string, any>()
  for (const u of userTargets.data ?? []) targetMap.set(u.id, { kind: 'user', ...u, avatarUrl: avatarMedia.get(u.avatar_id) ?? null })
  for (const m of messageTargets.data ?? []) targetMap.set(m.id, { kind: 'message', ...m, author: authorMap.get(m.author_id) ?? null })
  for (const v of serverTargets.data ?? []) targetMap.set(v.id, { kind: 'server', ...v, owner: authorMap.get(v.owner_id) ?? null })
  const enriched = rows.map((r: any) => ({ ...r, reporter: reporterMap.get(r.reporter_id) ?? null, target: targetMap.get(r.target_id) ?? { kind: 'unknown', id: r.target_id } }))
  return { items: enriched, page, perPage, total: count ?? 0 }
}

async function setReportState(actorId: string, reportId: string, status: string, note: string | null) {
  if (!['open', 'reviewing', 'resolved', 'dismissed'].includes(status)) throw new AdminError('INVALID_REPORT_STATUS')
  const { data: report, error: reportError } = await adminDb.from('st_reports').select('*').eq('id', reportId).maybeSingle()
  if (reportError || !report) throw new AdminError('REPORT_NOT_FOUND', 404)
  const { data: before } = await adminDb.from('duper_admin_report_state').select('*').eq('report_id', reportId).maybeSingle()
  const payload = {
    report_id: reportId,
    status,
    resolution_note: note,
    updated_by: actorId,
    updated_at: nowIso(),
    resolved_at: status === 'resolved' || status === 'dismissed' ? nowIso() : null,
  }
  const { data: after, error } = await adminDb.from('duper_admin_report_state').upsert(payload, { onConflict: 'report_id' }).select('*').single()
  if (error) throw new AdminError('REPORT_UPDATE_FAILED', 500)
  await audit(actorId, 'report.status.update', 'report', reportId, note, before, after)
  return after
}

async function listFiles(args: Record<string, unknown>) {
  const page = clampInt(args.page, 1, 1, 100000)
  const perPage = clampInt(args.perPage, 25, 1, 100)
  const search = safeText(args.search, 120)
  let query = adminDb.from('st_files').select('id,tag,owner_id,filename,object_path,content_type,size,created_at', { count: 'exact' })
    .order('created_at', { ascending: false }).range((page - 1) * perPage, page * perPage - 1)
  if (search) query = query.ilike('filename', `%${search.replace(/[%,]/g, '')}%`)
  const { data, count, error } = await query
  if (error) throw new AdminError('FILES_UNAVAILABLE', 503)
  const items = await Promise.all((data ?? []).map(async (file: any) => {
    const { data: signed } = await adminDb.storage.from(BUCKET).createSignedUrl(file.object_path, 600)
    return { ...file, previewUrl: signed?.signedUrl ?? null }
  }))
  return { items, page, perPage, total: count ?? 0 }
}

async function deleteFile(actorId: string, fileId: string, reason: string | null) {
  const { data: file, error } = await adminDb.from('st_files').select('*').eq('id', fileId).maybeSingle()
  if (error || !file) throw new AdminError('FILE_NOT_FOUND', 404)
  if (file.tag !== 'attachments') throw new AdminError('FILE_DELETE_REQUIRES_ATTACHMENT_REFERENCE_CHECK', 409)
  const [stringRefs, objectRefs] = await Promise.all([
    adminDb.from('st_messages').select('id').contains('attachments', [fileId]).limit(1),
    adminDb.from('st_messages').select('id').contains('attachments', [{ _id: fileId, tag: 'attachments' }]).limit(1),
  ])
  if (stringRefs.error || objectRefs.error) throw new AdminError('FILE_REFERENCE_CHECK_FAILED', 503)
  if ((stringRefs.data?.length ?? 0) > 0 || (objectRefs.data?.length ?? 0) > 0) throw new AdminError('FILE_STILL_REFERENCED', 409)
  const { error: storageError } = await adminDb.storage.from(BUCKET).remove([file.object_path])
  if (storageError) throw new AdminError('FILE_DELETE_FAILED', 500)
  const { error: metadataError } = await adminDb.from('st_files').delete().eq('id', fileId)
  if (metadataError) throw new AdminError('FILE_METADATA_DELETE_FAILED', 500)
  await audit(actorId, 'file.delete', 'file', fileId, reason, file, null)
  return { success: true }
}

async function listAudit(args: Record<string, unknown>) {
  const page = clampInt(args.page, 1, 1, 100000)
  const perPage = clampInt(args.perPage, 50, 1, 100)
  const { data, count, error } = await adminDb.from('duper_admin_audit').select('*', { count: 'exact' })
    .order('created_at', { ascending: false }).range((page - 1) * perPage, page * perPage - 1)
  if (error) throw new AdminError('AUDIT_UNAVAILABLE', 503)
  return { items: data ?? [], page, perPage, total: count ?? 0 }
}

async function accountSearch(args: Record<string, unknown>) {
  const search = safeText(args.search, 120)
  const page = clampInt(args.page, 1, 1, 100000)
  const perPage = clampInt(args.perPage, 25, 1, 100)
  let query = adminDb.from('st_users').select('id,auth_id,username,display_name,email,created_at', { count: 'exact' })
    .order('created_at', { ascending: false }).range((page - 1) * perPage, page * perPage - 1)
  if (search) query = query.or(`email.ilike.%${search.replace(/[(),%]/g, '')}%,username.ilike.%${search.replace(/[(),%]/g, '')}%,id.eq.${search}`)
  const { data, count, error } = await query
  if (error) throw new AdminError('ACCOUNTS_UNAVAILABLE', 503)
  const rows = await Promise.all((data ?? []).map(async (profile: any) => {
    const result = profile.auth_id ? await adminDb.auth.admin.getUserById(profile.auth_id) : null
    if (result?.error) throw new AdminError('AUTH_ACCOUNT_UNAVAILABLE', 503)
    const authUser = result?.data.user ?? null
    return {
      ...profile,
      email: authUser?.email ?? profile.email ?? null,
      providers: authUser?.app_metadata?.providers ?? [],
      identities: (authUser?.identities ?? []).map((x: any) => ({ provider: x.provider, identityId: x.identity_id })),
      emailConfirmed: !!authUser?.email_confirmed_at,
      lastSignInAt: authUser?.last_sign_in_at ?? null,
      bannedUntil: (authUser as any)?.banned_until ?? null,
    }
  }))
  return { items: rows, page, perPage, total: count ?? 0 }
}

async function dispatch(actorId: string, action: string, args: Record<string, unknown>) {
  if (action === 'status') return { ok: true, mfaRequired: true }
  if (action === 'overview') return overview(actorId)
  if (action === 'users.list') return listUsers(args)
  if (action === 'users.detail') return getUserDetail(safeText(args.id, 80))
  if (action === 'users.update') return updateUser(actorId, safeText(args.id, 80), args.patch, safeText(args.reason, 1000) || null)
  if (action === 'users.ban') return setGlobalBan(actorId, safeText(args.id, 80), true, safeText(args.duration, 20) || '876000h', safeText(args.reason, 1000) || null)
  if (action === 'users.unban') return setGlobalBan(actorId, safeText(args.id, 80), false, 'none', safeText(args.reason, 1000) || null)
  if (action === 'users.sessions.revoke') {
    const id = safeText(args.id, 80)
    const { data: user } = await adminDb.from('st_users').select('id,auth_id').eq('id', id).maybeSingle()
    if (!user?.auth_id) throw new AdminError('USER_NOT_FOUND', 404)
    const { data: revoked, error } = await adminDb.from('st_sessions').delete().eq('auth_id', user.auth_id).select('id')
    if (error) throw new AdminError('SESSION_REVOCATION_FAILED', 500)
    await audit(actorId, 'user.sessions.revoke', 'user', id, safeText(args.reason, 1000) || null, null, { revoked: revoked?.length ?? 0 })
    return { success: true, revoked: revoked?.length ?? 0 }
  }
  if (action === 'users.reset') {
    const id = safeText(args.id, 80)
    const { data: user } = await adminDb.from('st_users').select('id,auth_id,email').eq('id', id).maybeSingle()
    if (!user?.auth_id) throw new AdminError('USER_NOT_FOUND', 404)
    const { data: authUser, error: authError } = await adminDb.auth.admin.getUserById(user.auth_id)
    if (authError || !authUser.user?.email) throw new AdminError('AUTH_ACCOUNT_UNAVAILABLE', 503)
    const recoveryClient = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, { auth: { persistSession: false, autoRefreshToken: false } })
    const { error } = await recoveryClient.auth.resetPasswordForEmail(authUser.user.email)
    if (error) throw new AdminError('RESET_EMAIL_FAILED', 502)
    await audit(actorId, 'user.password_recovery_email', 'user', id, safeText(args.reason, 1000) || null, null, { email: authUser.user.email })
    return { success: true, email: authUser.user.email }
  }
  if (action === 'users.email') {
    const id = safeText(args.id, 80)
    const email = safeText(args.email, 254).toLowerCase()
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) throw new AdminError('INVALID_EMAIL')
    const { data: user } = await adminDb.from('st_users').select('id,auth_id,email').eq('id', id).maybeSingle()
    if (!user?.auth_id) throw new AdminError('USER_NOT_FOUND', 404)
    const { data: authBefore } = await adminDb.auth.admin.getUserById(user.auth_id)
    const { error } = await adminDb.auth.admin.updateUserById(user.auth_id, { email })
    if (error) throw new AdminError('EMAIL_UPDATE_FAILED', 400)
    const { error: profileEmailError } = await adminDb.from('st_users').update({ email }).eq('id', id)
    if (profileEmailError) {
      console.error('Auth email changed but Duper profile email sync failed', profileEmailError.message)
      throw new AdminError('EMAIL_PROFILE_SYNC_FAILED', 500)
    }
    await audit(actorId, 'user.email.update', 'user', id, safeText(args.reason, 1000) || null, { email: authBefore.user?.email ?? null }, { email })
    return { success: true, email }
  }
  if (action === 'servers.list') return listServers(args)
  if (action === 'servers.detail') return getServerDetail(safeText(args.id, 80))
  if (action === 'servers.update') return updateServer(actorId, safeText(args.id, 80), args.patch, safeText(args.reason, 1000) || null)
  if (action === 'servers.channelUpdate') return updateChannel(actorId, safeText(args.id, 80), args.patch, safeText(args.reason, 1000) || null)
  if (action === 'servers.memberUpdate') return updateServerMember(actorId, safeText(args.serverId, 80), safeText(args.userId, 80), args.patch, safeText(args.reason, 1000) || null)
  if (action === 'servers.memberBan') return setServerMemberBan(actorId, safeText(args.serverId, 80), safeText(args.userId, 80), true, safeText(args.reason, 1000) || null)
  if (action === 'servers.memberUnban') return setServerMemberBan(actorId, safeText(args.serverId, 80), safeText(args.userId, 80), false, safeText(args.reason, 1000) || null)
  if (action === 'reports.list') return listReports(args)
  if (action === 'reports.update') return setReportState(actorId, safeText(args.id, 80), safeText(args.status, 20), safeText(args.note, 1000) || null)
  if (action === 'files.list') return listFiles(args)
  if (action === 'files.delete') return deleteFile(actorId, safeText(args.id, 80), safeText(args.reason, 1000) || null)
  if (action === 'accounts.list') return accountSearch(args)
  if (action === 'audit.list') return listAudit(args)
  throw new AdminError('UNKNOWN_ACTION', 404)
}

Deno.serve(async (req: Request) => {
  const origin = req.headers.get('origin')
  if (!ADMIN_ORIGIN || origin !== ADMIN_ORIGIN) return fail('ORIGIN_NOT_ALLOWED', 403, origin)
  if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: corsHeaders(origin) })
  if (req.method !== 'POST') return fail('METHOD_NOT_ALLOWED', 405, origin)
  if (!SUPABASE_URL || !SUPABASE_ANON_KEY || !SUPABASE_SERVICE_ROLE_KEY) return fail('ADMIN_FUNCTION_MISCONFIGURED', 503, origin)

  try {
    const rawBody = await req.text()
    if (rawBody.length > 64 * 1024) return fail('PAYLOAD_TOO_LARGE', 413, origin)
    let body: unknown = null
    try { body = JSON.parse(rawBody) } catch { body = null }
    if (!body || typeof body !== 'object' || Array.isArray(body)) return fail('INVALID_REQUEST', 400, origin)
    const action = safeText((body as any).action, 80)
    if (!action) return fail('INVALID_REQUEST', 400, origin)

    const auth = await authorize(req, action)
    if (action === 'status') {
      return json({ result: { ok: true, actor: { id: auth.actor.id, email: auth.actor.email }, currentLevel: auth.currentLevel, nextLevel: auth.nextLevel } }, 200, origin)
    }
    const result = await dispatch(auth.actor.id, action, asObject((body as any).args) ?? {})
    return json({ result }, 200, origin)
  } catch (error) {
    if (error instanceof AdminError) return fail(error.message, error.status, origin)
    console.error('Duper admin request failed', error)
    return fail('INTERNAL_ERROR', 500, origin)
  }
})
