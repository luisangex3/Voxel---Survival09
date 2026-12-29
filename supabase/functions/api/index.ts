import { createClient } from 'npm:@supabase/supabase-js@2.45.4'

const URL_ = Deno.env.get('SUPABASE_URL')!
const SERVICE = Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!
const ANON = Deno.env.get('SUPABASE_ANON_KEY')!
const db = createClient(URL_, SERVICE, { auth: { persistSession: false, autoRefreshToken: false } })
const SERVER = '01DUPERSERVER0000000000000'
const BUCKET = 'duper-files'
// Enable after Storage Image Transformations is available and enabled for this project.
const IMAGE_TRANSFORMS_ENABLED = Deno.env.get('ENABLE_IMAGE_TRANSFORMATIONS') === 'true'
const HEADERS = {
  'content-type': 'application/json',
  'access-control-allow-origin': '*',
  'access-control-allow-headers': 'authorization, content-type, x-session-token, x-mfa-ticket, idempotency-key',
  'access-control-allow-methods': 'GET,POST,PUT,PATCH,DELETE,OPTIONS',
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: HEADERS })
const empty = (status = 204) => new Response(null, { status, headers: { 'access-control-allow-origin': '*' } })
const err = (type: string, status = 400) => json({ type }, status)
const hex = (bytes: Uint8Array) => Array.from(bytes, x => x.toString(16).padStart(2, '0')).join('')
const sha = async (value: string) => hex(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(value))))
const alphabet = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'
function ulid() {
  let t = Date.now(), out = ''
  for (let i = 0; i < 10; i++) { out = alphabet[t % 32] + out; t = Math.floor(t / 32) }
  for (const b of crypto.getRandomValues(new Uint8Array(16))) out += alphabet[b % 32]
  return out
}
const inviteCode = () => hex(crypto.getRandomValues(new Uint8Array(6))).slice(0, 10).toUpperCase()
const bodyJson = async (req: Request) => { try { return await req.json() } catch { return {} } }
const resource = (id: string | null, tag: string) => id ? { _id: id, tag } : null
async function session(token: string | null) {
  if (!token) return null
  const tokenHash = await sha(token)
  const { data } = await db.from('st_sessions').select('auth_id,id,last_active_at').eq('token_hash', tokenHash).maybeSingle()
  if (data) {
    const lastActive = data.last_active_at ? new Date(data.last_active_at).getTime() : 0
    if (!lastActive || Date.now() - lastActive > 30_000) {
      // Presence heartbeat is best-effort; do not make every API request wait
      // for this auxiliary write before returning its actual response.
      const heartbeat = db.from('st_sessions')
        .update({ last_active_at: new Date().toISOString() })
        .eq('token_hash', tokenHash)
        .then(
          ({ error }) => {
            if (error) console.warn('Session activity heartbeat update failed', error.message)
          },
          (error: unknown) => {
            console.warn('Session activity heartbeat update failed', error)
          },
        )
      // @ts-ignore Supabase Edge Runtime provides EdgeRuntime; local deno check omits its declaration.
      EdgeRuntime.waitUntil(heartbeat)
    }
  }
  return data ? { authId: data.auth_id as string, sessionId: data.id as string, tokenHash } : null
}
const profile = async (authId: string) =>
  (await db.from('st_users').select('*').eq('auth_id', authId).maybeSingle()).data
async function relationStatus(from: string, to: string) {
  const { data } = await db.from('st_relations').select('status').eq('user_id', from).eq('target_user_id', to).maybeSingle()
  return data?.status ?? 'None'
}
async function userObject(u: any, viewerId?: string) {
  let relationship = 'None'
  if (viewerId && u.id === viewerId) relationship = 'User'
  else if (viewerId) relationship = await relationStatus(viewerId, u.id)
  const { data: relations } = await db.from('st_relations').select('target_user_id,status').eq('user_id', u.id)
  const prof = u.profile && typeof u.profile === 'object'
    ? { ...u.profile, background: typeof u.profile.background === 'string' ? resource(u.profile.background, 'backgrounds') : u.profile.background }
    : null
  const { data: activeSession } = u.auth_id
    ? await db.from('st_sessions').select('id').eq('auth_id', u.auth_id)
      .gte('last_active_at', new Date(Date.now() - 90_000).toISOString()).limit(1).maybeSingle()
    : { data: null }
  return {
    _id: u.id, username: u.username, discriminator: u.discriminator,
    display_name: u.display_name, pronouns: u.pronouns,
    avatar: resource(u.avatar_id, 'avatars'),
    relations: (relations ?? []).map((r: any) => ({ _id: r.target_user_id, status: r.status })),
    badges: u.badges ?? 0, status: u.status ?? null, profile: prof,
    flags: u.flags ?? 0, privileged: u.privileged ?? false,
    bot: u.bot ?? null, relationship, online: !!activeSession,
  }
}
async function publishRelationshipEvent(recipientId: string, changedUserId: string, status: string) {
  const { data: changedUser, error: userError } = await db.from('st_users')
    .select('*').eq('id', changedUserId).maybeSingle()
  if (userError || !changedUser) {
    if (userError) console.error('Relationship notification user lookup failed', userError)
    return
  }
  const payload = {
    type: 'UserRelationship',
    id: changedUserId,
    user: await userObject(changedUser, recipientId),
    status,
  }
  const { error } = await db.from('st_events').insert({
    event_type: 'UserRelationship',
    user_id: recipientId,
    payload,
  })
  if (error) console.error('Relationship notification event insert failed', error)
}
async function publishRelationshipPair(userA: string, userB: string, statusA: string, statusB: string) {
  await Promise.all([
    publishRelationshipEvent(userA, userB, statusA),
    publishRelationshipEvent(userB, userA, statusB),
  ])
}

async function userObjects(users: any[], viewerId?: string) {
  const rows = users ?? []
  if (!rows.length) return []

  // Ready can contain many members. Fetch relationship rows in batches instead
  // of issuing two extra queries for every user in the list.
  const ids = rows.map((u: any) => u.id).filter((id: unknown): id is string => typeof id === 'string')
  const authIds = [...new Set(rows.map((u: any) => u.auth_id).filter((id: unknown): id is string => typeof id === 'string'))]
  const onlineAuthIds = new Set<string>()
  for (let i = 0; i < authIds.length; i += 250) {
    const { data: activeSessions, error: presenceError } = await db.from('st_sessions')
      .select('auth_id').in('auth_id', authIds.slice(i, i + 250))
      .gte('last_active_at', new Date(Date.now() - 90_000).toISOString())
    if (presenceError) console.error('Ready presence lookup failed', presenceError)
    for (const active of activeSessions ?? []) onlineAuthIds.add(String((active as any).auth_id))
  }
  const chunks: string[][] = []
  for (let i = 0; i < ids.length; i += 250) chunks.push(ids.slice(i, i + 250))
  const relationResults = await Promise.all(chunks.map(chunk =>
    db.from('st_relations').select('user_id,target_user_id,status').in('user_id', chunk)
  ))
  const relationsByUser = new Map<string, Array<{ _id: string; status: string }>>()
  const viewerStatuses = new Map<string, string>()
  for (const result of relationResults) {
    if (result.error) console.error('Ready relationship batch failed', result.error)
    for (const relation of result.data ?? []) {
      const userId = String((relation as any).user_id)
      const targetId = String((relation as any).target_user_id)
      const status = String((relation as any).status)
      const list = relationsByUser.get(userId) ?? []
      list.push({ _id: targetId, status })
      relationsByUser.set(userId, list)
      if (viewerId && userId === viewerId) viewerStatuses.set(targetId, status)
    }
  }

  return rows.map((u: any) => {
    const prof = u.profile && typeof u.profile === 'object'
      ? { ...u.profile, background: typeof u.profile.background === 'string' ? resource(u.profile.background, 'backgrounds') : u.profile.background }
      : null
    const relationship = viewerId
      ? (u.id === viewerId ? 'User' : viewerStatuses.get(u.id) ?? 'None')
      : 'None'
    return {
      _id: u.id, username: u.username, discriminator: u.discriminator,
      display_name: u.display_name, pronouns: u.pronouns,
      avatar: resource(u.avatar_id, 'avatars'),
      relations: relationsByUser.get(u.id) ?? [],
      badges: u.badges ?? 0, status: u.status ?? null, profile: prof,
      flags: u.flags ?? 0, privileged: u.privileged ?? false,
      bot: u.bot ?? null, relationship, online: onlineAuthIds.has(u.auth_id),
    }
  })
}
async function publishServerMemberEvent(eventType: 'ServerMemberJoin' | 'ServerMemberLeave', serverId: string, userId: string) {
  const { error } = await db.from('st_events').insert({
    event_type: eventType,
    server_id: serverId,
    payload: { type: eventType, id: serverId, user: userId },
  })
  if (error) console.error('Server member realtime event insert failed', eventType, error)
}

async function publishMemberSystemMessage(
  serverId: string,
  eventType: 'user_joined' | 'user_left' | 'user_kicked' | 'user_banned',
  targetUserId: string,
  actorId: string,
) {
  const { data: server, error: serverError } = await db.from('st_servers')
    .select('system_messages').eq('id', serverId).maybeSingle()
  if (serverError || !server) {
    if (serverError) console.error('System message server lookup failed', serverError)
    return
  }
  const config = server.system_messages ?? {}
  // Older servers may only have user_joined configured. Reuse that channel
  // for newly supported kick/ban notices unless the event was explicitly disabled.
  const hasExplicitChannel = Object.prototype.hasOwnProperty.call(config, eventType)
  const channelId = hasExplicitChannel ? config[eventType] : config.user_joined
  if (typeof channelId !== 'string' || !channelId) return

  const { data: channel, error: channelError } = await db.from('st_channels')
    .select('id').eq('id', channelId).eq('server_id', serverId)
    .eq('channel_type', 'TextChannel').maybeSingle()
  if (channelError || !channel) {
    if (channelError) console.error('System message channel lookup failed', channelError)
    return
  }

  const { error } = await db.from('st_messages').insert({
    id: ulid(),
    channel_id: channelId,
    author_id: actorId,
    system: { type: eventType, id: targetUserId },
    mentions: [targetUserId],
  })
  if (error) console.error('Member system message insert failed', eventType, error)
}

function scheduleMemberLifecycleEvents(
  frameType: 'ServerMemberJoin' | 'ServerMemberLeave',
  serverId: string,
  targetUserId: string,
  actorId: string,
  systemType?: 'user_joined' | 'user_left' | 'user_kicked' | 'user_banned',
) {
  const tasks: Promise<void>[] = [publishServerMemberEvent(frameType, serverId, targetUserId)]
  if (systemType) tasks.push(publishMemberSystemMessage(serverId, systemType, targetUserId, actorId))
  // @ts-ignore Supabase Edge Runtime keeps lifecycle events running after the HTTP response.
  EdgeRuntime.waitUntil(Promise.all(tasks))
}

function channelObject(c: any, recipients?: string[]) {
  return {
    _id: c.id, channel_type: c.channel_type,
    user: c.user_id ?? undefined, name: c.name, owner: c.owner_id ?? undefined,
    description: c.description ?? undefined, recipients: recipients ?? c.recipients ?? [],
    icon: resource(c.icon_id, 'icons'), last_message_id: c.last_message_id ?? undefined,
    active: c.active ?? true, permissions: c.permissions ?? undefined,
    server: c.server_id ?? undefined, role_permissions: c.role_permissions ?? {},
    default_permissions: c.default_permissions ?? undefined, nsfw: c.nsfw ?? false,
    slowmode: c.slowmode ?? 0,
    parent_id: c.parent_id ?? undefined,
    forum_tags: c.forum_tags ?? [],
    forum_tag_ids: c.forum_tag_ids ?? [],
    forum_pinned: c.forum_pinned ?? false,
    forum_pinned_at: c.forum_pinned_at ?? undefined,
    forum_guidelines: c.forum_guidelines ?? undefined,
    forum_require_tag: c.forum_require_tag ?? false,
    forum_layout: c.forum_layout ?? 'list',
    forum_sort_order: c.forum_sort_order ?? 'activity',
    forum_auto_archive_minutes: c.forum_auto_archive_minutes ?? 4320,
    default_reaction_emoji: c.default_reaction_emoji ?? undefined,
    archived: c.archived ?? false,
    locked: c.locked ?? false,
    archived_at: c.archived_at ?? undefined,
    starter_message_id: c.starter_message_id ?? undefined,
    message_count: Number(c.message_count ?? 0),
    last_activity_at: c.last_activity_at ?? c.created_at ?? undefined,
  }
}
function serverObject(s: any, channels: any[]) {
  return {
    _id: s.id, owner: s.owner_id, name: s.name, description: s.description ?? '',
    channels: channels.filter((c: any) => c.server_id === s.id && !c.parent_id).map((c: any) => c.id),
    categories: s.categories ?? [], system_messages: s.system_messages ?? {},
    roles: Object.fromEntries(Object.entries(s.roles ?? {}).map(([id, role]: [string, any]) => [id, {
      ...role, icon: typeof role.icon === 'string' ? resource(role.icon, 'icons') : role.icon,
    }])),
    default_permissions: s.default_permissions ?? 7340032,
    icon: resource(s.icon_id, 'icons'), banner: resource(s.banner_id, 'banners'),
    flags: s.flags ?? 0, analytics: s.analytics ?? false, discoverable: s.discoverable ?? false,
    discovery_category: s.discovery_category ?? null, discovery_tags: s.discovery_tags ?? [],
    discoverable_at: s.discoverable_at ?? null, member_count: Number(s.member_count ?? 0),
  }
}
function messageObject(m: any) {
  const attachments = (m.attachments ?? []).map((a: any) =>
    typeof a === 'string' ? resource(a, 'attachments') : a
  )
  return {
    _id: m.id, nonce: m.nonce, channel: m.channel_id, author: m.author_id,
    content: m.content, reactions: m.reactions ?? {}, replies: m.replies ?? [],
    attachments, edited: m.edited_at ?? undefined, embeds: m.embeds ?? [],
    mentions: m.mentions ?? [], masquerade: m.masquerade ?? undefined,
    system: m.system ?? undefined, webhook: m.webhook ?? undefined,
    interactions: m.interactions ?? undefined, pinned: m.pinned ?? false,
    flags: m.flags ?? 0,
  }
}
type SafeEmbedField = { name: string; value: string; inline?: boolean }

function normalizeEmbedLineBreaks(value: string): string {
  return value
    .replace(/\\r\\n/g, '\n')
    .replace(/\\n/g, '\n')
    .replace(/\r\n/g, '\n')
    .replace(/\r/g, '\n')
}
function safeHttpUrl(value: unknown): string | undefined {
  if (typeof value !== 'string' || value.length > 2048) return undefined
  try {
    const url = new URL(value)
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.toString() : undefined
  } catch { return undefined }
}
function sanitizeEmbedPayloads(input: unknown): { embeds?: any[]; error?: string } {
  if (!Array.isArray(input)) return { embeds: [] }
  if (input.length > 10) return { error: 'TooManyEmbeds' }
  const safe: any[] = []
  let totalText = 0
  for (const raw of input) {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return { error: 'InvalidEmbed' }
    const e = raw as Record<string, any>
    const out: Record<string, any> = { type: 'Website' }
    const addText = (key: string, max: number) => {
      const value = e[key]
      if (value == null || value === '') return true
      if (typeof value !== 'string' || value.length > max) return false
      const safeValue = key === 'description' ? normalizeEmbedLineBreaks(value) : value
      out[key] = safeValue
      totalText += safeValue.length
      return true
    }
    if (!addText('title', 256) || !addText('description', 4096)) return { error: 'EmbedTextTooLong' }
    for (const key of ['url', 'original_url']) {
      if (e[key] == null || e[key] === '') continue
      const url = safeHttpUrl(e[key])
      if (!url) return { error: 'InvalidEmbedUrl' }
      out[key] = url
    }
    if (e.colour != null) {
      if (typeof e.colour !== 'string' || !/^#?[0-9a-fA-F]{6}$/.test(e.colour)) return { error: 'InvalidEmbedColour' }
      out.colour = e.colour.startsWith('#') ? e.colour : '#' + e.colour
    }
    if (e.icon_url != null) {
      const url = safeHttpUrl(e.icon_url)
      if (!url) return { error: 'InvalidEmbedUrl' }
      out.icon_url = url
    }
    if (e.site_name != null) {
      if (typeof e.site_name !== 'string' || e.site_name.length > 256) return { error: 'InvalidEmbed' }
      out.site_name = e.site_name
      totalText += e.site_name.length
    }
    for (const key of ['image', 'thumbnail'] as const) {
      if (e[key] == null) continue
      if (typeof e[key] !== 'object' || Array.isArray(e[key])) return { error: 'InvalidEmbedImage' }
      const imageUrl = safeHttpUrl(e[key].url)
      if (!imageUrl) return { error: 'InvalidEmbedUrl' }
      const image: Record<string, any> = { url: imageUrl }
      for (const dimension of ['width', 'height'] as const) {
        const value = Number(e[key][dimension])
        if (Number.isFinite(value) && value > 0 && value <= 8192) image[dimension] = Math.round(value)
      }
      if (typeof e[key].animated === 'boolean') image.animated = e[key].animated
      out[key] = image
    }
    if (e.author != null) {
      if (typeof e.author !== 'object' || Array.isArray(e.author) ||
          typeof e.author.name !== 'string' || e.author.name.length < 1 || e.author.name.length > 256) return { error: 'InvalidEmbedAuthor' }
      const author: Record<string, any> = { name: e.author.name }
      totalText += e.author.name.length
      if (e.author.url != null) {
        const url = safeHttpUrl(e.author.url)
        if (!url) return { error: 'InvalidEmbedUrl' }
        author.url = url
      }
      if (e.author.icon_url != null) {
        const url = safeHttpUrl(e.author.icon_url)
        if (!url) return { error: 'InvalidEmbedUrl' }
        author.icon_url = url
      }
      out.author = author
    }
    if (e.footer != null) {
      if (typeof e.footer !== 'object' || Array.isArray(e.footer) ||
          typeof e.footer.text !== 'string' || e.footer.text.length > 2048) return { error: 'InvalidEmbedFooter' }
      const footer: Record<string, any> = { text: e.footer.text }
      totalText += e.footer.text.length
      if (e.footer.icon_url != null) {
        const url = safeHttpUrl(e.footer.icon_url)
        if (!url) return { error: 'InvalidEmbedUrl' }
        footer.icon_url = url
      }
      out.footer = footer
    }
    if (e.fields != null) {
      if (!Array.isArray(e.fields) || e.fields.length > 25) return { error: 'InvalidEmbedFields' }
      out.fields = []
      for (const field of e.fields) {
        if (!field || typeof field.name !== 'string' || typeof field.value !== 'string' ||
            field.name.length < 1 || field.name.length > 256 ||
            field.value.length < 1 || field.value.length > 1024) return { error: 'InvalidEmbedField' }
        const safeField: SafeEmbedField = {
          name: normalizeEmbedLineBreaks(field.name),
          value: normalizeEmbedLineBreaks(field.value),
        }
        if (typeof field.inline === 'boolean') safeField.inline = field.inline
        totalText += safeField.name.length + safeField.value.length
        out.fields.push(safeField)
      }
    }
    if (e.timestamp != null) {
      const timestamp = new Date(String(e.timestamp))
      if (!Number.isFinite(timestamp.getTime())) return { error: 'InvalidEmbedTimestamp' }
      out.timestamp = timestamp.toISOString()
    }
    safe.push(out)
  }
  if (totalText > 6000) return { error: 'EmbedTotalTextTooLong' }
  return { embeds: safe }
}
function memberObject(m: any) {
  return {
    _id: { server: m.server_id, user: m.user_id }, joined_at: m.joined_at,
    avatar: resource(m.avatar_id, 'avatars'), roles: m.roles ?? [],
    nickname: m.nickname ?? undefined, pronouns: m.pronouns ?? undefined,
    timeout: m.timeout_until ?? undefined,
  }
}

async function publishChannelCreateToUsers(channel: any, userIds: string[]) {
  const recipientsList = [...new Set(userIds.map(String))]
  const channelData = channelObject(channel, recipientsList)
  const eventRows = recipientsList.map((userId) => ({
    event_type: 'ChannelCreate',
    user_id: userId,
    payload: channelData,
  }))
  for (let start = 0; start < eventRows.length; start += 100) {
    const { error } = await db.from('st_events').insert(eventRows.slice(start, start + 100))
    if (error) console.error('Direct/group channel create realtime event insert failed', channel.id, error)
  }
}

async function publishChannelDeleteToUser(channelId: string, userId: string) {
  const { error } = await db.from('st_events').insert({
    event_type: 'ChannelDelete',
    user_id: userId,
    payload: { id: channelId },
  })
  if (error) console.error('Direct/group channel delete realtime event insert failed', channelId, userId, error)
}

async function publishChannelUpdate(channel: any, clear: string[] = []) {
  const channelId = String(channel.id)
  const { error } = await db.from('st_events').insert({
    event_type: 'ChannelUpdate',
    server_id: channel.server_id ?? null,
    channel_id: channelId,
    payload: {
      type: 'ChannelUpdate',
      id: channelId,
      data: channelObject(channel),
      ...(clear.length ? { clear } : {}),
    },
  })
  if (error) console.error('Channel update realtime event insert failed', channelId, error)
}

async function publishServerUpdate(server: any, clear: string[] = []) {
  const mapped = serverObject(server, [])
  const { channels: _channelIds, ...data } = mapped
  const serverId = String(server.id)
  const { error } = await db.from('st_events').insert({
    event_type: 'ServerUpdate',
    server_id: serverId,
    payload: {
      type: 'ServerUpdate',
      id: serverId,
      data,
      ...(clear.length ? { clear } : {}),
    },
  })
  if (error) console.error('Server update realtime event insert failed', serverId, error)
}

async function publishServerRoleUpdate(server: any, roleId: string, clear: string[] = []) {
  const serverId = String(server.id)
  const roleData = serverObject(server, []).roles?.[roleId] ?? server.roles?.[roleId]
  const { error } = await db.from('st_events').insert({
    event_type: 'ServerRoleUpdate',
    server_id: serverId,
    payload: {
      type: 'ServerRoleUpdate',
      id: serverId,
      role_id: roleId,
      data: roleData,
      ...(clear.length ? { clear } : {}),
    },
  })
  if (error) console.error('Server role update realtime event insert failed', serverId, roleId, error)
}

async function publishServerRoleRanksUpdate(server: any) {
  const serverId = String(server.id)
  const ranks = Object.keys(server.roles ?? {}).sort((left, right) =>
    Number(server.roles?.[left]?.rank ?? Number.MAX_VALUE) -
    Number(server.roles?.[right]?.rank ?? Number.MAX_VALUE)
  )
  const { error } = await db.from('st_events').insert({
    event_type: 'ServerRoleRanksUpdate',
    server_id: serverId,
    payload: { type: 'ServerRoleRanksUpdate', id: serverId, ranks },
  })
  if (error) console.error('Server role ranks realtime event insert failed', serverId, error)
}

async function publishServerRoleDelete(serverId: string, roleId: string) {
  const { error } = await db.from('st_events').insert({
    event_type: 'ServerRoleDelete',
    server_id: serverId,
    payload: { type: 'ServerRoleDelete', id: serverId, role_id: roleId },
  })
  if (error) console.error('Server role delete realtime event insert failed', serverId, roleId, error)
}

async function publishServerMemberUpdate(member: any, clear: string[] = []) {
  const serverId = String(member.server_id)
  const userId = String(member.user_id)
  const { error } = await db.from('st_events').insert({
    event_type: 'ServerMemberUpdate',
    server_id: serverId,
    payload: {
      type: 'ServerMemberUpdate',
      id: { server: serverId, user: userId },
      data: memberObject(member),
      ...(clear.length ? { clear } : {}),
    },
  })
  if (error) console.error('Server member update realtime event insert failed', serverId, userId, error)
}

async function publishUserUpdateToContacts(updatedUserId: string, clear: string[] = []) {
  const recipientsSet = new Set<string>()
  const pageSize = 500

  const [outgoingFriends, incomingFriends, memberships, channelMemberships] = await Promise.all([
    db.from('st_relations').select('target_user_id')
      .eq('user_id', updatedUserId).eq('status', 'Friend'),
    db.from('st_relations').select('user_id')
      .eq('target_user_id', updatedUserId).eq('status', 'Friend'),
    db.from('st_members').select('server_id').eq('user_id', updatedUserId),
    db.from('st_channel_recipients').select('channel_id').eq('user_id', updatedUserId),
  ])
  if (outgoingFriends.error || incomingFriends.error || memberships.error || channelMemberships.error) {
    console.error('User update recipient lookup failed', {
      outgoingFriends: outgoingFriends.error,
      incomingFriends: incomingFriends.error,
      memberships: memberships.error,
      channelMemberships: channelMemberships.error,
    })
    return
  }

  for (const row of outgoingFriends.data ?? []) recipientsSet.add(String(row.target_user_id))
  for (const row of incomingFriends.data ?? []) recipientsSet.add(String(row.user_id))

  const serverIds = [...new Set((memberships.data ?? []).map((row: any) => String(row.server_id)))]
  for (let start = 0; start < serverIds.length; start += 100) {
    const batch = serverIds.slice(start, start + 100)
    for (let offset = 0; ; offset += pageSize) {
      const { data, error } = await db.from('st_members').select('user_id')
        .in('server_id', batch).neq('user_id', updatedUserId)
        .order('user_id', { ascending: true }).range(offset, offset + pageSize - 1)
      if (error) {
        console.error('User update shared-server lookup failed', error)
        return
      }
      for (const row of data ?? []) recipientsSet.add(String(row.user_id))
      if ((data ?? []).length < pageSize) break
    }
  }

  const channelIds = [...new Set((channelMemberships.data ?? []).map((row: any) => String(row.channel_id)))]
  for (let start = 0; start < channelIds.length; start += 100) {
    const batch = channelIds.slice(start, start + 100)
    for (let offset = 0; ; offset += pageSize) {
      const { data, error } = await db.from('st_channel_recipients').select('user_id')
        .in('channel_id', batch).neq('user_id', updatedUserId)
        .order('user_id', { ascending: true }).range(offset, offset + pageSize - 1)
      if (error) {
        console.error('User update shared-DM lookup failed', error)
        return
      }
      for (const row of data ?? []) recipientsSet.add(String(row.user_id))
      if ((data ?? []).length < pageSize) break
    }
  }

  recipientsSet.delete(updatedUserId)
  const eventRows = [...recipientsSet].map((recipientId) => ({
    event_type: 'UserUpdate',
    user_id: recipientId,
    payload: {
      id: updatedUserId,
      ...(clear.length ? { clear } : {}),
    },
  }))
  for (let start = 0; start < eventRows.length; start += 100) {
    const { error } = await db.from('st_events').insert(eventRows.slice(start, start + 100))
    if (error) console.error('User update realtime event insert failed', error)
  }
}

async function publishServerDeleteToMembers(serverId: string) {
  const recipients = new Set<string>()
  const pageSize = 500
  for (let offset = 0; ; offset += pageSize) {
    const { data, error } = await db.from('st_members').select('user_id')
      .eq('server_id', serverId).order('user_id', { ascending: true })
      .range(offset, offset + pageSize - 1)
    if (error) {
      console.error('Server delete recipient lookup failed', serverId, error)
      return
    }
    for (const member of data ?? []) recipients.add(String(member.user_id))
    if ((data ?? []).length < pageSize) break
  }
  const eventRows = [...recipients].map((userId) => ({
    event_type: 'ServerDelete',
    user_id: userId,
    payload: { id: serverId },
  }))
  for (let start = 0; start < eventRows.length; start += 100) {
    const { error } = await db.from('st_events').insert(eventRows.slice(start, start + 100))
    if (error) console.error('Server delete realtime event insert failed', serverId, error)
  }
}

async function publishMessageRealtime(eventType: string, channel: any, payload: any) {
  const { error } = await db.from('st_events').insert({
    event_type: eventType,
    server_id: channel.server_id ?? null,
    channel_id: channel.id,
    payload,
  })
  if (error) console.error('Message realtime event insert failed', eventType, channel.id, error)
}
function pollViewFromRows(poll: any, options: any[], votes: any[], viewerId: string) {
  const counts = new Map<string, number>()
  const myVotes = new Set<string>()
  const voters = new Set<string>()
  for (const vote of votes ?? []) {
    const optionId = String(vote.option_id)
    counts.set(optionId, (counts.get(optionId) ?? 0) + 1)
    voters.add(String(vote.user_id))
    if (vote.user_id === viewerId) myVotes.add(optionId)
  }

  const expired = poll.expires_at ? new Date(poll.expires_at).getTime() <= Date.now() : false
  return {
    id: poll.id,
    question: poll.question,
    created_by: poll.created_by,
    allow_multiselect: poll.allow_multiselect,
    expires_at: poll.expires_at,
    closed_at: poll.closed_at,
    is_closed: !!poll.closed_at || expired,
    total_votes: voters.size,
    my_votes: [...myVotes],
    options: (options ?? []).map((option: any) => ({
      id: option.id,
      text: option.label,
      position: option.position,
      votes: counts.get(option.id) ?? 0,
      me_voted: myVotes.has(option.id),
    })),
  }
}

async function pollView(pollId: string, viewerId: string) {
  const { data: poll, error: pollError } = await db.from('st_polls')
    .select('*').eq('id', pollId).maybeSingle()
  if (pollError || !poll) return null

  const [{ data: options, error: optionError }, { data: votes, error: voteError }] = await Promise.all([
    db.from('st_poll_options').select('*').eq('poll_id', pollId).order('position', { ascending: true }),
    db.from('st_poll_votes').select('option_id,user_id').eq('poll_id', pollId),
  ])
  if (optionError || voteError) throw optionError ?? voteError

  return pollViewFromRows(poll, options ?? [], votes ?? [], viewerId)
}

async function hydrateMessagePolls(rows: any[], viewerId: string) {
  const messages = (rows ?? []).map(messageObject)

  // Stored messages keep compact attachment IDs. Resolve filename, MIME type and
  // size in batches so the Android client can render images inline instead of
  // treating every upload as an opaque file.
  const attachmentIds = [...new Set((rows ?? []).flatMap((row: any) =>
    (row.attachments ?? [])
      .map((item: any) => typeof item === 'string' ? item : item?._id ?? item?.id)
      .filter((id: any) => typeof id === 'string' && id.length > 0)
  ))]
  if (attachmentIds.length) {
    const filesById = new Map<string, any>()
    for (let offset = 0; offset < attachmentIds.length; offset += 200) {
      const batch = attachmentIds.slice(offset, offset + 200)
      const { data: files, error: fileError } = await db.from('st_files')
        .select('id,tag,filename,content_type,size')
        .eq('tag', 'attachments')
        .in('id', batch)
      if (fileError) {
        console.error('Message attachment metadata lookup failed', fileError)
        continue
      }
      for (const file of files ?? []) filesById.set(file.id, file)
    }

    for (let index = 0; index < messages.length; index++) {
      const row = rows[index]
      messages[index].attachments = (row.attachments ?? []).map((item: any) => {
        const id = typeof item === 'string' ? item : item?._id ?? item?.id
        const file = typeof id === 'string' ? filesById.get(id) : null
        const existing = typeof item === 'string' ? resource(item, 'attachments') : (item ?? {})
        if (!file) return existing
        const contentType = String(file.content_type ?? 'application/octet-stream').toLowerCase()
        const type = contentType.startsWith('image/') ? 'Image'
          : contentType.startsWith('video/') ? 'Video'
          : contentType.startsWith('audio/') ? 'Audio'
          : undefined
        return {
          ...existing,
          _id: file.id,
          tag: 'attachments',
          filename: file.filename,
          content_type: contentType,
          size: Number(file.size ?? 0),
          ...(type ? { metadata: { ...(existing.metadata ?? {}), type } } : {}),
        }
      })
    }
  }

  // Most message pages contain no polls. Avoid a round-trip to st_polls
  // unless a stored message actually carries the poll embed marker.
  const pollMessageIds = (rows ?? [])
    .filter((row: any) => Array.isArray(row.embeds) &&
      row.embeds.some((embed: any) => embed?.type === 'poll' || typeof embed?.poll?.id === 'string'))
    .map((row: any) => row.id)
    .filter(Boolean)
  if (!pollMessageIds.length) return messages

  const { data: polls, error: pollError } = await db.from('st_polls')
    .select('*').in('message_id', pollMessageIds)
  if (pollError || !polls?.length) return messages

  const pollIds = polls.map((poll: any) => poll.id)
  const votesPromise = (async () => {
    const allVotes: any[] = []
    for (let offset = 0; ; offset += 1000) {
      const { data, error } = await db.from('st_poll_votes')
        .select('poll_id,option_id,user_id')
        .in('poll_id', pollIds)
        .order('poll_id', { ascending: true })
        .order('option_id', { ascending: true })
        .order('user_id', { ascending: true })
        .range(offset, offset + 999)
      if (error) throw error
      const page = data ?? []
      allVotes.push(...page)
      if (page.length < 1000) break
    }
    return allVotes
  })()
  const [
    { data: options, error: optionError },
    allVotes,
  ] = await Promise.all([
    db.from('st_poll_options').select('*').in('poll_id', pollIds).order('position', { ascending: true }),
    votesPromise,
  ])
  if (optionError) throw optionError

  const optionsByPoll = new Map<string, any[]>()
  for (const option of options ?? []) {
    const list = optionsByPoll.get(option.poll_id) ?? []
    list.push(option)
    optionsByPoll.set(option.poll_id, list)
  }
  const votesByPoll = new Map<string, any[]>()
  for (const vote of allVotes ?? []) {
    const list = votesByPoll.get(vote.poll_id) ?? []
    list.push(vote)
    votesByPoll.set(vote.poll_id, list)
  }

  const pollByMessage = new Map<string, any>(polls.map((poll: any) => [poll.message_id, poll]))
  const viewsByPoll = new Map<string, any>()
  for (const poll of polls) {
    viewsByPoll.set(
      poll.id,
      pollViewFromRows(
        poll,
        optionsByPoll.get(poll.id) ?? [],
        votesByPoll.get(poll.id) ?? [],
        viewerId,
      ),
    )
  }

  return messages.map((message: any) => {
    const poll = pollByMessage.get(message._id)
    if (!poll) return message
    const pollView = viewsByPoll.get(poll.id)
    if (!pollView) return message
    const embeds = Array.isArray(message.embeds) ? [...message.embeds] : []
    const index = embeds.findIndex((embed: any) => embed?.type === 'poll' || embed?.poll?.id === poll.id)
    const pollEmbed = { type: 'poll', poll: pollView }
    if (index >= 0) embeds[index] = pollEmbed
    else embeds.push(pollEmbed)
    return { ...message, embeds }
  })
}

async function publishPollUpdate(channelId: string, pollId: string, viewerId: string) {
  const poll = await pollView(pollId, viewerId)
  if (!poll) return null
  const [{ data: record }, { data: channel }] = await Promise.all([
    db.from('st_polls').select('message_id').eq('id', pollId).maybeSingle(),
    db.from('st_channels').select('server_id').eq('id', channelId).maybeSingle(),
  ])
  const eventPoll = poll ? {
    ...poll,
    my_votes: [],
    options: (poll.options ?? []).map((option: any) => ({ ...option, me_voted: false })),
  } : null
  const { error } = await db.from('st_events').insert({
    event_type: 'PollUpdate',
    server_id: channel?.server_id ?? null,
    channel_id: channelId,
    payload: { type: 'PollUpdate', channel: channelId, id: record?.message_id ?? null, poll: eventPoll },
  })
  if (error) console.error('Poll realtime event insert failed', error)
  return poll
}
async function membership(userId: string, serverId: string) {
  const { data } = await db.from('st_members').select('user_id').eq('server_id', serverId).eq('user_id', userId).maybeSingle()
  return data !== null
}
async function canAccessServerMedia(userId: string, serverId: string): Promise<boolean> {
  const { data: server, error } = await db.from('st_servers')
    .select('owner_id')
    .eq('id', serverId)
    .maybeSingle()
  if (error || !server) return false
  return server.owner_id === userId || await membership(userId, serverId)
}
const toBigInt = (value: any): bigint => {
  try { return BigInt(value ?? 0) } catch { return 0n }
}
const applyOverride = (current: bigint, override: any): bigint => {
  if (!override) return current
  const allow = toBigInt(override.a ?? override.allow ?? 0)
  const deny = toBigInt(override.d ?? override.deny ?? 0)
  return (current | allow) & ~deny
}

// Bit 42 is reserved by Duper for the server-wide Administrator permission.
// All currently defined safe permission bits fit in the first 52 bits.
const ADMINISTRATOR_PERMISSION = 1n << 42n
const ALL_SAFE_PERMISSIONS = (1n << 52n) - 1n
const VIEW_AND_HISTORY_PERMISSIONS = (1n << 20n) | (1n << 21n)

// Match the Android client: lower rank values are higher roles. Apply
// permissions from lower priority to higher priority so the highest assigned
// role resolves conflicting allow/deny bits last.
function memberRoleIdsByPriority(server: any, member: any): string[] {
  const assigned = new Set<string>((member.roles ?? []).map((id: unknown) => String(id)))
  const roles = server.roles && typeof server.roles === 'object' ? server.roles : {}
  const rankOf = (roleId: string) => {
    const rank = Number(roles[roleId]?.rank)
    return Number.isFinite(rank) ? rank : Number.MAX_SAFE_INTEGER
  }
  return Object.keys(roles)
    .filter((roleId) => assigned.has(roleId))
    .sort((left, right) => rankOf(right) - rankOf(left))
}

function serverRolePermissionBits(server: any, member: any): bigint {
  let permissions = toBigInt(server.default_permissions ?? 7340032)
  for (const roleId of memberRoleIdsByPriority(server, member)) {
    permissions = applyOverride(permissions, server.roles?.[roleId]?.permissions)
  }
  return permissions
}

function highestAssignedRoleRank(server: any, member: any): number {
  const ranks = (member?.roles ?? [])
    .map((roleId: unknown) => Number(server.roles?.[String(roleId)]?.rank))
    .filter((rank: number) => Number.isFinite(rank))
  return ranks.length ? Math.min(...ranks) : Number.MAX_VALUE
}

function canManageRoleByHierarchy(
  server: any,
  actorId: string,
  actorMember: any,
  roleId: string,
): boolean {
  if (server.owner_id === actorId) return true
  if (!actorMember) return false
  const role = server.roles?.[roleId]
  if (!role) return false
  const targetRank = Number(role.rank ?? Number.MAX_VALUE)
  return targetRank > highestAssignedRoleRank(server, actorMember)
}

function canManageMemberByHierarchy(
  server: any,
  actorId: string,
  actorMember: any,
  targetId: string,
  targetMember: any,
): boolean {
  if (server.owner_id === actorId) return true
  if (targetId === server.owner_id) return false
  // The Android UI lets a member adjust their own lower-ranked roles, but
  // the role-change diff is still restricted below to roles they can manage.
  if (targetId === actorId) return !!actorMember
  if (!actorMember || !targetMember) return false
  return highestAssignedRoleRank(server, targetMember) >
    highestAssignedRoleRank(server, actorMember)
}

function actorManageablePermissionMask(server: any, actorId: string, actorMember: any): bigint {
  const permissions = server.owner_id === actorId
    ? ALL_SAFE_PERMISSIONS | ADMINISTRATOR_PERMISSION
    : serverRolePermissionBits(server, actorMember)
  if ((permissions & ADMINISTRATOR_PERMISSION) !== 0n) {
    return ALL_SAFE_PERMISSIONS | ADMINISTRATOR_PERMISSION
  }
  let mask = permissions & ALL_SAFE_PERMISSIONS
  // ManagePermissions can grant Administrator to a lower-ranked role, as
  // exposed by the Android role editor; it cannot grant unrelated bits.
  if ((permissions & (1n << 2n)) !== 0n) mask |= ADMINISTRATOR_PERMISSION
  return mask
}

async function loadServerRoleContext(serverId: string, actorId: string) {
  const [{ data: server, error: serverError }, { data: actorMember, error: memberError }] =
    await Promise.all([
      db.from('st_servers').select('*').eq('id', serverId).maybeSingle(),
      db.from('st_members').select('roles,timeout_until')
        .eq('server_id', serverId).eq('user_id', actorId).maybeSingle(),
    ])
  return { server, actorMember, error: serverError ?? memberError }
}

function applyMemberPermissionRestrictions(permissions: bigint, member: any): bigint {
  if (member.timeout_until && new Date(member.timeout_until).getTime() > Date.now()) {
    // Timeouts remain effective even for administrators.
    return permissions & VIEW_AND_HISTORY_PERMISSIONS
  }
  return permissions
}

function resolveChannelPermissions(userId: string, c: any, server: any, member: any): bigint {
  // Require membership before granting even an owner's channel permissions.
  if (!server || !member) return 0n
  if (server.owner_id === userId) return (1n << 63n) - 1n

  const serverPermissions = serverRolePermissionBits(server, member)
  const isAdministrator = (serverPermissions & ADMINISTRATOR_PERMISSION) !== 0n
  let permissions: bigint

  if (isAdministrator) {
    // Discord-style Administrator bypasses every channel-level allow/deny.
    permissions = ALL_SAFE_PERMISSIONS
  } else {
    permissions = applyOverride(serverPermissions, c.default_permissions)
    for (const roleId of memberRoleIdsByPriority(server, member)) {
      permissions = applyOverride(permissions, c.role_permissions?.[roleId])
    }
  }

  return applyMemberPermissionRestrictions(permissions, member)
}
async function effectiveChannelPermissions(userId: string, c: any): Promise<bigint> {
  if (!c.server_id) return (1n << 63n) - 1n
  const [{ data: server }, { data: member }] = await Promise.all([
    db.from('st_servers').select('*').eq('id', c.server_id).maybeSingle(),
    db.from('st_members').select('roles,timeout_until').eq('server_id', c.server_id).eq('user_id', userId).maybeSingle(),
  ])
  if (c.parent_id) {
    const { data: parent } = await db.from('st_channels').select('*').eq('id', c.parent_id).maybeSingle()
    if (!parent || parent.channel_type !== 'ForumChannel') return 0n
    return resolveChannelPermissions(userId, parent, server, member)
  }
  return resolveChannelPermissions(userId, c, server, member)
}
async function serverPermission(userId: string, server: any): Promise<bigint> {
  if (server.owner_id === userId) return (1n << 63n) - 1n
  const { data: member } = await db.from('st_members').select('roles,timeout_until').eq('server_id', server.id).eq('user_id', userId).maybeSingle()
  if (!member) return 0n

  let permissions = serverRolePermissionBits(server, member)
  if ((permissions & ADMINISTRATOR_PERMISSION) !== 0n) {
    permissions = ALL_SAFE_PERMISSIONS
  }
  return applyMemberPermissionRestrictions(permissions, member)
}
function filterChannelsVisibleToMember(userId: string, server: any, member: any, channels: any[]) {
  const rootChannels = channels.filter((channel: any) => !channel.parent_id)
  if (server.owner_id === userId) return rootChannels
  if (!member) return []

  const serverPermissions = serverRolePermissionBits(server, member)
  if ((serverPermissions & ADMINISTRATOR_PERMISSION) !== 0n) {
    // Administrator can see channels even when @everyone or a role denies VIEW_CHANNEL.
    return rootChannels
  }

  return rootChannels.filter((channel: any) => {
    let channelPermissions = applyOverride(serverPermissions, channel.default_permissions)
    for (const roleId of memberRoleIdsByPriority(server, member)) {
      channelPermissions = applyOverride(channelPermissions, channel.role_permissions?.[roleId])
    }
    channelPermissions = applyMemberPermissionRestrictions(channelPermissions, member)
    return (channelPermissions & (1n << 20n)) !== 0n
  })
}
async function getChannelAccess(userId: string, channelId: string): Promise<{ channel: any; permissions: bigint } | null> {
  // Keep this lookup explicit instead of relying on a nested PostgREST embed.
  // A failed/empty embedded relation used to look exactly like a non-member,
  // causing every attachment in an otherwise valid DM to return 404.
  const { data: c, error: channelError } = await db.from('st_channels')
    .select('*')
    .eq('id', channelId)
    .maybeSingle()
  if (channelError) {
    console.error('Channel access lookup failed', { channelId, message: channelError.message })
    return null
  }
  if (!c) return null

  if (!c.server_id) {
    // DM and group-DM access is based on the explicit recipient relation.
    // Query it directly so a missing PostgREST relationship cache cannot
    // silently make all recipients appear unauthorized.
    const { data: recipient, error: recipientError } = await db.from('st_channel_recipients')
      .select('user_id')
      .eq('channel_id', channelId)
      .eq('user_id', userId)
      .maybeSingle()
    if (recipientError) {
      console.error('DM recipient access lookup failed', {
        channelId,
        userId,
        message: recipientError.message,
      })
      return null
    }
    return recipient
      ? { channel: c, permissions: (1n << 63n) - 1n }
      : null
  }

  const [{ data: server, error: serverError }, { data: member, error: memberError }] = await Promise.all([
    db.from('st_servers').select('*').eq('id', c.server_id).maybeSingle(),
    db.from('st_members').select('roles,timeout_until')
      .eq('server_id', c.server_id).eq('user_id', userId).maybeSingle(),
  ])
  if (serverError || memberError) {
    console.error('Server channel access lookup failed', {
      channelId,
      userId,
      serverError: serverError?.message ?? null,
      memberError: memberError?.message ?? null,
    })
    return null
  }
  if (!server || !member) return null

  let permissionChannel = c
  if (c.parent_id) {
    const { data: parent, error: parentError } = await db.from('st_channels')
      .select('*').eq('id', c.parent_id).maybeSingle()
    if (parentError || !parent || parent.channel_type !== 'ForumChannel' || parent.server_id !== c.server_id) {
      if (parentError) console.error('Parent forum access lookup failed', parentError.message)
      return null
    }
    permissionChannel = parent
  }
  return {
    channel: c,
    permissions: resolveChannelPermissions(userId, permissionChannel, server, member),
  }
}
async function canReadChannel(userId: string, channelId: string) {
  const access = await getChannelAccess(userId, channelId)
  return access && (access.permissions & (1n << 20n)) !== 0n ? access.channel : null
}
async function canSendMessage(userId: string, c: any) {
  if (!c.server_id) return true
  const permissions = await effectiveChannelPermissions(userId, c)
  return (permissions & (1n << 22n)) !== 0n
}
async function canSendEmbeds(userId: string, c: any) {
  if (!c.server_id) return true
  const permissions = await effectiveChannelPermissions(userId, c)
  return (permissions & (1n << 26n)) !== 0n
}
async function canManageServer(userId: string, serverId: string, bit: bigint) {
  const { data: s } = await db.from('st_servers').select('*').eq('id', serverId).maybeSingle()
  if (!s) return false
  const permissions = await serverPermission(userId, s)
  return (permissions & bit) === bit
}

let cachedFcmAccessToken: string | null = null
let cachedFcmAccessTokenExpiresAt = 0
let missingFcmCredentialLogged = false

function base64UrlEncode(value: string | Uint8Array): string {
  const bytes = typeof value === 'string' ? new TextEncoder().encode(value) : value
  let binary = ''
  for (let i = 0; i < bytes.length; i += 1) binary += String.fromCharCode(bytes[i])
  return btoa(binary).replace(/=/g, '').replace(/\+/g, '-').replace(/\//g, '_')
}

function decodePrivateKey(pem: string): ArrayBuffer {
  const base64 = pem.replace(/-----BEGIN PRIVATE KEY-----/g, '')
    .replace(/-----END PRIVATE KEY-----/g, '').replace(/\s+/g, '')
  const binary = atob(base64)
  const bytes = new Uint8Array(binary.length)
  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.charCodeAt(index)
  }
  return bytes.buffer
}

async function fcmAccessToken(account: any): Promise<string> {
  if (cachedFcmAccessToken && cachedFcmAccessTokenExpiresAt > Date.now() + 60_000) {
    return cachedFcmAccessToken
  }
  const tokenUri = String(account.token_uri ?? 'https://oauth2.googleapis.com/token')
  const issuedAt = Math.floor(Date.now() / 1000)
  const header = base64UrlEncode(JSON.stringify({ alg: 'RS256', typ: 'JWT' }))
  const claims = base64UrlEncode(JSON.stringify({
    iss: account.client_email,
    scope: 'https://www.googleapis.com/auth/firebase.messaging',
    aud: tokenUri,
    iat: issuedAt,
    exp: issuedAt + 3600,
  }))
  const unsigned = header + '.' + claims
  const key = await crypto.subtle.importKey(
    'pkcs8',
    decodePrivateKey(String(account.private_key ?? '')),
    { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' },
    false,
    ['sign'],
  )
  const signature = new Uint8Array(await crypto.subtle.sign(
    'RSASSA-PKCS1-v1_5', key, new TextEncoder().encode(unsigned),
  ))
  const assertion = unsigned + '.' + base64UrlEncode(signature)
  const response = await fetch(tokenUri, {
    method: 'POST',
    headers: { 'content-type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({
      grant_type: 'urn:ietf:params:oauth:grant-type:jwt-bearer',
      assertion,
    }),
  })
  const result = await response.json().catch(() => ({}))
  if (!response.ok || !result.access_token) {
    throw new Error('FCM OAuth token exchange failed (' + response.status + ')')
  }
  cachedFcmAccessToken = String(result.access_token)
  cachedFcmAccessTokenExpiresAt = Date.now() + Number(result.expires_in ?? 3600) * 1000
  return cachedFcmAccessToken
}

async function fetchAllServerMembers(serverId: string) {
  const members: any[] = []
  const pageSize = 500
  const maximumRows = 100_000

  for (let offset = 0; offset < maximumRows; offset += pageSize) {
    const { data, error } = await db.from('st_members')
      .select('user_id,roles,timeout_until')
      .eq('server_id', serverId)
      .order('user_id', { ascending: true })
      .range(offset, offset + pageSize - 1)
    if (error) return { data: null, error }
    const page = data ?? []
    members.push(...page)
    if (page.length < pageSize) return { data: members, error: null }
  }

  return {
    data: null,
    error: new Error('Server member list exceeded the supported notification batch size.'),
  }
}

async function sendMessagePush(channel: any, message: any) {
  if (!channel?.id || !message?.id || !message?.author_id) return
  const rawCredential = Deno.env.get('FCM_SERVICE_ACCOUNT_JSON')
  if (!rawCredential) {
    if (!missingFcmCredentialLogged) {
      console.warn('FCM delivery is disabled: set the FCM_SERVICE_ACCOUNT_JSON Supabase secret.')
      missingFcmCredentialLogged = true
    }
    return
  }

  let account: any
  try {
    account = JSON.parse(rawCredential)
  } catch {
    console.error('FCM_SERVICE_ACCOUNT_JSON is not valid JSON')
    return
  }
  const projectId = String(account.project_id ?? '')
  if (!projectId || !account.client_email || !account.private_key) {
    console.error('FCM service-account JSON is missing project_id/client_email/private_key')
    return
  }

  const messageText = String(message.content ?? '')
  const everyoneMention = /(?:^|\s)@everyone\b|<@EVERYONE>/i.test(messageText)
  const onlineMention = /(?:^|\s)@online\b|<@ONLINE>/i.test(messageText)
  // The Android client serializes role mentions as <%ROLE_ID>. Also accept
  // the older <@&ROLE_ID> notation for compatibility with previously sent text.
  const roleMentionIds = [...new Set(
    [...messageText.matchAll(/<%([0-9A-HJKMNP-TV-Z]{26})>|<@&([A-Z0-9]{26})>/g)]
      .map((match) => String(match[1] ?? match[2] ?? ''))
      .filter(Boolean),
  )].slice(0, 20)

  let targetIds: string[]
  if (channel.server_id) {
    if (everyoneMention || onlineMention) {
      const [{ data: server, error: serverError }, { data: members, error: memberError }] = await Promise.all([
        db.from('st_servers').select('*').eq('id', channel.server_id).maybeSingle(),
        fetchAllServerMembers(String(channel.server_id)),
      ])
      if (serverError || memberError || !server) {
        console.error('FCM mass-mention recipient lookup failed', serverError ?? memberError)
        return
      }

      // Include only members who can actually view the channel (including
      // channel role overwrites), and never notify the message author.
      targetIds = (members ?? [])
        .filter((member: any) =>
          filterChannelsVisibleToMember(member.user_id, server, member, [channel]).length > 0
        )
        .map((member: any) => String(member.user_id))

      if (server.owner_id) targetIds.push(String(server.owner_id))

      if (onlineMention && targetIds.length) {
        const users: any[] = []
        for (let offset = 0; offset < targetIds.length; offset += 200) {
          const { data, error } = await db.from('st_users')
            .select('id,auth_id')
            .in('id', targetIds.slice(offset, offset + 200))
          if (error) {
            console.error('FCM online-mention user lookup failed', error)
            return
          }
          users.push(...(data ?? []))
        }
        const authIds = [...new Set(users.map((user: any) => user.auth_id).filter(Boolean))]
        const activeAuthIds = new Set<string>()
        for (let offset = 0; offset < authIds.length; offset += 200) {
          const { data: sessions, error: sessionError } = await db.from('st_sessions')
            .select('auth_id')
            .in('auth_id', authIds.slice(offset, offset + 200))
            .gte('last_active_at', new Date(Date.now() - 90_000).toISOString())
          if (sessionError) {
            console.error('FCM online-mention presence lookup failed', sessionError)
            return
          }
          for (const session of sessions ?? []) activeAuthIds.add(String(session.auth_id))
        }
        targetIds = (users ?? [])
          .filter((user: any) => user.auth_id && activeAuthIds.has(String(user.auth_id)))
          .map((user: any) => String(user.id))
      }
    } else {
      const mentionedIds = [...new Set((message.mentions ?? []).filter((id: any) =>
        typeof id === 'string' && id.length > 0 && id !== message.author_id
      ))]
      targetIds = []
      if (mentionedIds.length) {
        const { data: members, error: memberError } = await db.from('st_members')
          .select('user_id').eq('server_id', channel.server_id).in('user_id', mentionedIds)
        if (memberError) {
          console.error('FCM mention recipient lookup failed', memberError)
          return
        }
        targetIds.push(...(members ?? []).map((member: any) => String(member.user_id)))
      }
      if (roleMentionIds.length) {
        const { data: members, error: memberError } = await fetchAllServerMembers(String(channel.server_id))
        if (memberError) {
          console.error('FCM role-mention recipient lookup failed', memberError)
          return
        }
        const requestedRoles = new Set(roleMentionIds)
        targetIds.push(...(members ?? [])
          .filter((member: any) =>
            Array.isArray(member.roles) &&
            member.roles.some((roleId: unknown) => requestedRoles.has(String(roleId)))
          )
          .map((member: any) => String(member.user_id)))
      }
      // Forum subscribers receive notifications for replies even when they are
      // not explicitly mentioned. This is the per-post Follow behavior from Discord.
      if (channel.parent_id) {
        const { data: followers, error: followerError } = await db.from('st_forum_post_followers')
          .select('user_id').eq('channel_id', channel.id)
        if (followerError) {
          console.error('Forum follower push lookup failed', followerError)
        } else {
          targetIds.push(...(followers ?? []).map((row: any) => String(row.user_id)))
        }
      }
      // A mention or an old forum follow must not bypass channel visibility.
      // Re-check membership and the current parent forum's permissions before
      // notifying anyone, because memberships and channel overwrites can change.
      if (targetIds.length) {
        const candidateIds = [...new Set(targetIds)]
        const { data: server, error: serverError } = await db.from('st_servers')
          .select('*').eq('id', channel.server_id).maybeSingle()
        if (serverError || !server) {
          console.error('FCM mention visibility server lookup failed', serverError)
          return
        }

        let visibilityChannel = channel
        if (channel.parent_id) {
          const { data: parentChannel, error: parentError } = await db.from('st_channels')
            .select('*').eq('id', channel.parent_id).maybeSingle()
          if (parentError || !parentChannel || parentChannel.channel_type !== 'ForumChannel') {
            console.warn('FCM forum follower visibility lookup failed', parentError)
            return
          }
          visibilityChannel = parentChannel
        }

        const { data: eligibleMembers, error: visibilityError } = await db.from('st_members')
          .select('user_id,roles,timeout_until')
          .eq('server_id', channel.server_id)
          .in('user_id', candidateIds)
        if (visibilityError) {
          console.error('FCM mention visibility membership lookup failed', visibilityError)
          return
        }

        const visibleIds = new Set<string>(
          (eligibleMembers ?? [])
            .filter((member: any) =>
              filterChannelsVisibleToMember(
                String(member.user_id),
                server,
                member,
                [visibilityChannel],
              ).length > 0
            )
            .map((member: any) => String(member.user_id))
        )
        if (server.owner_id && candidateIds.includes(String(server.owner_id))) {
          visibleIds.add(String(server.owner_id))
        }
        targetIds = candidateIds.filter((id) => visibleIds.has(id))
      }
      if (!targetIds.length) return
    }
  } else {
    targetIds = (await recipients(channel.id)).filter((id: string) => id !== message.author_id)
  }
  targetIds = [...new Set(targetIds)].filter((id) => id !== message.author_id)
  if (!targetIds.length) return

  const subscriptions: any[] = []
  for (let offset = 0; offset < targetIds.length; offset += 200) {
    const { data, error } = await db.from('st_push_subscriptions').select('user_id,auth_secret')
      .eq('endpoint', 'fcm').in('user_id', targetIds.slice(offset, offset + 200))
    if (error) {
      console.error('FCM subscription lookup failed', error)
      return
    }
    subscriptions.push(...(data ?? []))
  }

  const targets = subscriptions.filter((row: any) =>
    typeof row.auth_secret === 'string' && row.auth_secret.length > 20
  )
  if (!targets.length) return

  // Resolve the author and FCM authorization in parallel. The receiver fetches
  // the image from the signed Storage URL; this function never downloads avatar
  // bytes, and an unavailable avatar must never cancel message delivery.
  const [authorResult, accessTokenResult] = await Promise.allSettled([
    db.from('st_users')
      .select('username,display_name,avatar_id')
      .eq('id', message.author_id)
      .maybeSingle(),
    fcmAccessToken(account),
  ])
  if (authorResult.status === 'rejected') {
    console.warn('FCM author lookup failed; using a generic sender name', authorResult.reason)
  }
  if (accessTokenResult.status === 'rejected') {
    console.error('FCM credential could not be used', accessTokenResult.reason)
    return
  }
  const author = authorResult.status === 'fulfilled' ? authorResult.value.data : null
  const accessToken = accessTokenResult.value

  const authorName = String(author?.display_name || author?.username || 'Duper')
  let authorImage = ''
  if (typeof author?.avatar_id === 'string' && author.avatar_id.length > 0) {
    try {
      const { data: avatarFile, error: avatarFileError } = await db.from('st_files')
        .select('object_path')
        .eq('id', author.avatar_id)
        .eq('tag', 'avatars')
        .maybeSingle()
      if (avatarFileError) {
        console.warn('FCM avatar metadata lookup failed', avatarFileError)
      } else if (avatarFile?.object_path) {
        // The notification receiver runs without the user's session header.
        // Give it a short-lived signed URL for the public profile avatar; the
        // message itself is still delivered if avatar lookup/signing fails.
        const { data: signedAvatar, error: signedAvatarError } = await db.storage
          .from(BUCKET)
          .createSignedUrl(String(avatarFile.object_path), 60 * 60 * 24 * 7)
        if (signedAvatarError) {
          console.warn('FCM avatar URL signing failed', signedAvatarError)
        } else {
          authorImage = String(signedAvatar?.signedUrl ?? '')
        }
      }
    } catch (avatarError) {
      console.warn('FCM avatar resolution failed; Android will use sender initials', avatarError)
    }
  }
  let body = String(message.content ?? '').trim()
    || ((message.attachments ?? []).length ? 'Te ha enviado un archivo' : 'Te ha enviado un mensaje')

  // Push notifications use plain text; resolve internal user IDs to visible
  // names without changing the message stored in the conversation.
  const userMentionPattern = /<@!?([0-9A-HJKMNP-TV-Z]{26})>/g
  const mentionedUserIds = [...new Set(
    [...body.matchAll(userMentionPattern)].map((match) => match[1]),
  )].slice(0, 50)
  if (mentionedUserIds.length) {
    const { data: users, error: userLookupError } = await db.from('st_users')
      .select('id,username,display_name')
      .in('id', mentionedUserIds)
    const userNames = new Map<string, string>()
    if (userLookupError) {
      console.warn('FCM mention-name lookup failed', userLookupError)
    } else {
      for (const user of users ?? []) {
        const name = String(user.display_name || user.username || '').trim()
        if (name) userNames.set(String(user.id), name)
      }
    }
    body = body.replace(userMentionPattern, (_token, userId: string) =>
      '@' + (userNames.get(userId) || 'usuario')
    )
  }

  const roleBodyPattern = /<%([0-9A-HJKMNP-TV-Z]{26})>|<@&([A-Z0-9]{26})>/g
  const bodyRoleIds = [...new Set(
    [...body.matchAll(roleBodyPattern)].map((match) => String(match[1] ?? match[2] ?? '')),
  )].slice(0, 20)
  if (channel.server_id && bodyRoleIds.length) {
    const { data: serverRoles, error: rolesError } = await db.from('st_servers')
      .select('roles').eq('id', channel.server_id).maybeSingle()
    if (rolesError) {
      console.warn('FCM role-name lookup failed', rolesError)
    }
    const roles = serverRoles?.roles && typeof serverRoles.roles === 'object'
      ? serverRoles.roles
      : {}
    const roleNames = new Map<string, string>()
    for (const roleId of bodyRoleIds) {
      const name = String(roles[roleId]?.name ?? '').trim()
      if (name) roleNames.set(roleId, name)
    }
    body = body.replace(roleBodyPattern, (_token, currentId: string, legacyId: string) => {
      const roleId = String(currentId ?? legacyId ?? '')
      return '@' + (roleNames.get(roleId) || 'rol')
    })
  }

  const data = {
    type: 'push.message',
    author: String(message.author_id),
    body: body.slice(0, 1800),
    author_name: authorName.slice(0, 120),
    // A signed URL lets Android load the real profile image without a session header.
    // Empty means no avatar is configured or Storage signing failed; Android then
    // generates a deterministic initials avatar.
    image: authorImage,
    channel: String(channel.id),
    message: String(message.id),
  }
  const endpoint = 'https://fcm.googleapis.com/v1/projects/' +
    encodeURIComponent(projectId) + '/messages:send'

  // Bound concurrent FCM requests so one @everyone mention cannot flood
  // the worker or starve normal message delivery.
  for (let offset = 0; offset < targets.length; offset += 25) {
    await Promise.allSettled(targets.slice(offset, offset + 25).map(async (target: any) => {
      const response = await fetch(endpoint, {
        method: 'POST',
        headers: {
          authorization: 'Bearer ' + accessToken,
          'content-type': 'application/json',
        },
        body: JSON.stringify({
          message: {
            token: target.auth_secret,
            data,
            android: { priority: 'HIGH', ttl: '2419200s' },
          },
        }),
      })
      if (!response.ok) {
        const detail = await response.text().catch(() => '')
        console.warn('FCM send failed for user ' + target.user_id + ': ' +
          response.status + ' ' + detail.slice(0, 240))
      }
    }))
  }
}

function queueMessagePush(channel: any, message: any) {
  if (!channel || !message) return
  // @ts-ignore Supabase Edge Runtime keeps this background task alive after the response.
  EdgeRuntime.waitUntil(sendMessagePush(channel, message).catch((error) => {
    console.error('Message push delivery failed', error)
  }))
}

async function recipients(channelId: string) {
  const { data } = await db.from('st_channel_recipients').select('user_id').eq('channel_id', channelId)
  return (data ?? []).map((x: any) => x.user_id as string)
}
async function makeInvite(serverId: string, channelId: string, creatorId: string) {
  let code = inviteCode()
  for (let i = 0; i < 4; i++) {
    const { data } = await db.from('st_invites').select('code').eq('code', code).maybeSingle()
    if (!data) break
    code = inviteCode()
  }
  const { error } = await db.from('st_invites').insert({ code, server_id: serverId, channel_id: channelId, creator_id: creatorId })
  if (error) throw error
  return { type: 'Server', _id: code, server: serverId, creator: creatorId, channel: channelId }
}
async function getInvite(code: string) {
  const { data: inv } = await db.from('st_invites').select('*').eq('code', code).maybeSingle()
  if (!inv || (inv.expires_at && new Date(inv.expires_at).getTime() < Date.now()) || (inv.max_uses && inv.uses >= inv.max_uses)) return null
  const [{ data: s }, { data: c }, { data: creator }, { count }] = await Promise.all([
    db.from('st_servers').select('*').eq('id', inv.server_id).maybeSingle(),
    db.from('st_channels').select('*').eq('id', inv.channel_id).maybeSingle(),
    db.from('st_users').select('*').eq('id', inv.creator_id).maybeSingle(),
    db.from('st_members').select('*', { count: 'exact', head: true }).eq('server_id', inv.server_id),
  ])
  if (!s || !c) return null
  return {
    type: 'Server', code, server_id: s.id, server_name: s.name,
    server_icon: resource(s.icon_id, 'icons'), server_banner: resource(s.banner_id, 'banners'),
    server_flags: s.flags ?? 0, channel_id: c.id, channel_name: c.name,
    user_name: creator?.username ?? null, user_avatar: resource(creator?.avatar_id ?? null, 'avatars'),
    member_count: count ?? 0,
  }
}
async function ready(me: any) {
  await db.from('st_members').upsert({ server_id: SERVER, user_id: me.id }, { onConflict: 'server_id,user_id', ignoreDuplicates: true })
  const { data: memberships } = await db.from('st_members').select('server_id').eq('user_id', me.id)
  const serverIds = (memberships ?? []).map((x: any) => x.server_id)
  const { data: dmRows } = await db.from('st_channel_recipients').select('channel_id').eq('user_id', me.id)
  const dmIds = (dmRows ?? []).map((x: any) => x.channel_id)
  const [userRows, servers, serverChannels, dmChannels] = await Promise.all([
    db.from('st_users').select('*').eq('id', me.id),
    serverIds.length ? db.from('st_servers').select('*').in('id', serverIds) : Promise.resolve({ data: [] }),
    serverIds.length ? db.from('st_channels').select('*').in('server_id', serverIds).is('parent_id', null) : Promise.resolve({ data: [] }),
    dmIds.length ? db.from('st_channels').select('*').in('id', dmIds).is('server_id', null) : Promise.resolve({ data: [] }),
  ])
  const channels = [...(serverChannels.data ?? []), ...(dmChannels.data ?? [])]
  const channelIds = channels.map((c: any) => c.id)
  const recipientIdsByChannel = new Map<string, string[]>()
  if (channelIds.length) {
    const { data: recipientRows } = await db.from('st_channel_recipients')
      .select('channel_id,user_id').in('channel_id', channelIds)
    for (const row of recipientRows ?? []) {
      const channelId = (row as any).channel_id as string
      const list = recipientIdsByChannel.get(channelId) ?? []
      list.push((row as any).user_id as string)
      recipientIdsByChannel.set(channelId, list)
    }
  }
  const ids = new Set<string>([me.id])
  for (const list of recipientIdsByChannel.values()) for (const id of list) ids.add(id)
  if (serverIds.length) {
    const { data: memberIds } = await db.from('st_members').select('user_id').in('server_id', serverIds)
    for (const m of memberIds ?? []) ids.add((m as any).user_id)
  }
  const { data: users } = await db.from('st_users').select('*').in('id', [...ids])
  const userList = users ?? userRows.data ?? []
  const [mappedUsers, channelList] = await Promise.all([
    userObjects(userList, me.id),
    channels.map((c: any) => channelObject(c, recipientIdsByChannel.get(c.id) ?? [])),
  ])
  return {
    type: 'Ready',
    users: mappedUsers,
    servers: (servers.data ?? []).map((s: any) => serverObject(s, channels)),
    channels: channelList,
    emojis: [],
  }
}
type LiveSocketPeer = {
  socket: WebSocket
  userId: string
  pollNow: () => Promise<void>
  setFallback: (intervalMs: number) => void
}
const liveSockets = new Set<LiveSocketPeer>()
let eventWakeChannel: any = null
let eventWakeReady = false

// One Realtime subscription per Edge worker wakes all connected API sockets.
// The existing event-table poll remains as a recovery path if Realtime drops.
function ensureEventWakeChannel() {
  if (eventWakeChannel) return
  eventWakeChannel = db.channel('duper-api-event-wake')
    .on('postgres_changes', {
      event: 'INSERT',
      schema: 'public',
      table: 'st_events',
    }, () => {
      for (const peer of liveSockets) void peer.pollNow()
    })
    .subscribe((status: string) => {
      const ready = status === 'SUBSCRIBED'
      if (ready === eventWakeReady) return
      eventWakeReady = ready
      for (const peer of liveSockets) {
        peer.setFallback(ready ? 2500 : 1200)
        if (ready) void peer.pollNow()
      }
    })
}

function socket(req: Request) {
  const { socket: ws, response } = Deno.upgradeWebSocket(req, { idleTimeout: 0 })
  const send = (data: unknown) => ws.readyState === WebSocket.OPEN && ws.send(JSON.stringify(data))
  let timer: number | undefined, busy = false, pollAgain = false, userId: string | null = null, lastEventId = 0
  let activeSession: { authId: string; sessionId: string; tokenHash: string } | null = null
  let lastPresenceHeartbeat = 0
  let resolveClosed!: () => void
  const closed = new Promise<void>((resolve) => { resolveClosed = resolve })
  // @ts-ignore Supabase Edge Runtime keeps the worker alive while this socket is open.
  EdgeRuntime.waitUntil(closed)

  const poll = async () => {
    if (!userId) return
    if (busy) {
      // Never drop a realtime wake-up just because another poll is in flight.
      // A message committed during the previous query must be read immediately
      // after that query finishes, not wait for the next fallback timer.
      pollAgain = true
      return
    }

    busy = true
    try {
      do {
        pollAgain = false
        const { data: events, error } = await db.from('st_events')
          .select('id,event_type,user_id,server_id,channel_id,payload')
          .gt('id', lastEventId).order('id', { ascending: true }).limit(100)
        if (error) throw error
        const channelAccess = new Map<string, boolean>()
        for (const event of events ?? []) {
          lastEventId = Number(event.id)
          if (event.user_id && event.user_id !== userId) continue
          // Server channels are fully checked by canReadChannel, so a separate
          // membership query here would repeat work for every message event.
          if (event.server_id && !event.channel_id && !await membership(userId, event.server_id) &&
              !(event.event_type === 'ServerMemberLeave' && event.payload?.user === userId)) continue
          if (event.channel_id) {
            let allowed = channelAccess.get(event.channel_id)
            if (allowed === undefined) {
              allowed = !!(await canReadChannel(userId, event.channel_id))
              channelAccess.set(event.channel_id, allowed)
            }
            if (!allowed) continue
          }
          const payload = event.payload ?? {}
          if (event.event_type === 'UserRelationship') {
            send({ type: 'UserRelationship', ...payload })
          } else if (event.event_type === 'Message') {
            const [msg] = await hydrateMessagePolls([payload], userId)
            if (msg) send({ type: 'Message', ...msg })
          } else if (event.event_type === 'MessageUpdate') {
            const [msg] = await hydrateMessagePolls([payload], userId)
            if (msg) {
              const { _id, channel, ...data } = msg
              send({ type: 'MessageUpdate', id: _id, channel, data })
            }
          } else if (event.event_type === 'MessageDelete') {
            send({ type: 'MessageDelete', id: payload.id, channel: payload.channel })
          } else if (event.event_type === 'MessageReact' || event.event_type === 'MessageUnreact') {
            send({ type: event.event_type, ...payload })
          } else if (event.event_type === 'ChannelCreate') {
            send({ type: 'ChannelCreate', ...payload })
          } else if (event.event_type === 'ChannelUpdate') {
            send({ type: 'ChannelUpdate', ...payload })
          } else if (event.event_type === 'ChannelDelete') {
            send({ type: 'ChannelDelete', id: payload.id })
          } else if (event.event_type === 'ServerUpdate' ||
                     event.event_type === 'ServerMemberUpdate' ||
                     event.event_type === 'ServerRoleUpdate' ||
                     event.event_type === 'ServerRoleRanksUpdate' ||
                     event.event_type === 'ServerRoleDelete') {
            send({ type: event.event_type, ...payload })
          } else if (event.event_type === 'PollUpdate') {
            send({ type: 'PollUpdate', ...payload })
          } else if (event.event_type === 'EmojiCreate') {
            send({ type: 'EmojiCreate', ...payload })
          } else if (event.event_type === 'EmojiDelete') {
            send({ type: 'EmojiDelete', id: payload.id })
          } else if (event.event_type === 'UserUpdate') {
            const targetUserId = String(payload.id ?? '')
            if (targetUserId) {
              const { data: updatedUser, error: userError } = await db.from('st_users')
                .select('*').eq('id', targetUserId).maybeSingle()
              if (!userError && updatedUser) {
                send({
                  type: 'UserUpdate',
                  id: targetUserId,
                  data: await userObject(updatedUser, userId),
                  ...(Array.isArray(payload.clear) && payload.clear.length ? { clear: payload.clear } : {}),
                })
              }
            }
          } else if (event.event_type === 'ServerDelete') {
            send({ type: 'ServerDelete', id: payload.id })
          } else if (event.event_type === 'ServerMemberJoin' || event.event_type === 'ServerMemberLeave') {
            send({ type: event.event_type, id: payload.id, user: payload.user })
          }
        }
      } while (pollAgain && !!userId && ws.readyState === WebSocket.OPEN)
    } catch (e) {
      console.error('Realtime event polling failed', e)
    } finally {
      busy = false
      // Cover a wake-up that arrived while the database query was finishing.
      if (pollAgain && userId && ws.readyState === WebSocket.OPEN) void poll()
    }
  }

  ws.onclose = () => {
    clearInterval(timer)
    for (const peer of liveSockets) if (peer.socket === ws) liveSockets.delete(peer)
    if (liveSockets.size === 0 && eventWakeChannel) {
      const channel = eventWakeChannel
      eventWakeChannel = null
      eventWakeReady = false
      void db.removeChannel(channel)
    }
    resolveClosed()
  }
  ws.onerror = () => { try { ws.close() } catch { /* already closed */ } }
  ws.onmessage = async (event) => {
    try {
      const frame = JSON.parse(event.data)
      if (frame.type === 'Ping') {
        send({ type: 'Pong', data: frame.data })
        if (activeSession && Date.now() - lastPresenceHeartbeat >= 25_000) {
          lastPresenceHeartbeat = Date.now()
          const touchedAt = new Date(lastPresenceHeartbeat).toISOString()
          void (async () => {
            const { error } = await db.from('st_sessions')
              .update({ last_active_at: touchedAt }).eq('id', activeSession!.sessionId)
            if (error) console.error('Presence heartbeat update failed', error)
          })()
        }
        return
      }
      if (frame.type === 'BeginTyping' || frame.type === 'EndTyping') {
        if (!userId) return
        const channelId = String(frame.channel ?? '')
        const access = await getChannelAccess(userId, channelId)
        if (!access || (access.permissions & (1n << 20n)) === 0n) return
        // Beginning to type is a message action, so enforce SendMessages.
        // EndTyping remains allowed to clear an indicator after permissions
        // are revoked while a socket is already connected.
        if (frame.type === 'BeginTyping' && (access.permissions & (1n << 22n)) === 0n) return
        const outgoing = {
          type: frame.type === 'BeginTyping' ? 'ChannelStartTyping' : 'ChannelStopTyping',
          id: channelId, user: userId,
        }
        for (const peer of liveSockets) {
          if (peer.userId === userId || peer.socket.readyState !== WebSocket.OPEN) continue
          if (await canReadChannel(peer.userId, channelId)) peer.socket.send(JSON.stringify(outgoing))
        }
        return
      }
      if (frame.type !== 'Authenticate') return
      const auth = await session(frame.token)
      activeSession = auth
      const me = auth && await profile(auth.authId)
      if (!me) {
        send({ type: 'Error', error: 'InvalidSession' })
        return ws.close()
      }
      userId = me.id
      const peer: LiveSocketPeer = {
        socket: ws,
        userId: me.id,
        pollNow: poll,
        setFallback: (intervalMs: number) => {
          clearInterval(timer)
          timer = setInterval(poll, intervalMs) as unknown as number
        },
      }
      liveSockets.add(peer)
      ensureEventWakeChannel()
      const { data: latestEvent } = await db.from('st_events').select('id').order('id', { ascending: false }).limit(1).maybeSingle()
      lastEventId = Number(latestEvent?.id ?? 0)
      send({ type: 'Authenticated' })
      send(await ready(me))
      peer.setFallback(eventWakeReady ? 2500 : 1200)
      await poll()
    } catch (e) {
      console.error('Realtime frame failed', e)
    }
  }
  return response
}

Deno.serve(async (req: Request) => {
  try {
    if (req.method === 'OPTIONS') return empty()
    if (req.headers.get('upgrade')?.toLowerCase() === 'websocket') return socket(req)
    const url = new URL(req.url)
    let path = url.pathname
    const functionPrefix = '/functions/v1/api'
    if (path.startsWith(functionPrefix)) path = path.slice(functionPrefix.length)
    else path = path.replace(/^\/api/, '')
    if (!path || path === '/') path = '/'
    const route = req.method + ' ' + path
    const base = URL_ + '/functions/v1/api'

    if (route === 'GET /') return json({
      revolt: '0.8.0', ws: base.replace('https', 'wss'), app: base, vapid: '',
      features: {
        captcha: { enabled: false, key: '' }, email: false, invite_only: false,
        autumn: { enabled: true, url: base }, january: { enabled: false, url: base },
        voso: { enabled: false, url: base, ws: base.replace('https', 'wss') },
        livekit: { enabled: false, nodes: [] },
        limits: { global: { server_emoji: 50 }, default: { file_upload_size_limits: { attachments: 52428800, avatars: 8388608, icons: 8388608, banners: 16777216, backgrounds: 16777216, emojis: 8388608 } } },
      },
    })

    // Invite previews are public so invite links can be resolved before sign-in.
    if (req.method === 'GET' && path.startsWith('/invites/')) {
      const invite = await getInvite(decodeURIComponent(path.split('/')[2] ?? ''))
      return invite ? json(invite) : err('UnknownInvite', 404)
    }

    if (route === 'POST /auth/account/create') {
      const b = await bodyJson(req)
      const email = String(b.email ?? '').trim().toLowerCase()
      const password = String(b.password ?? '')
      const captchaToken = typeof b.captcha === 'string' ? b.captcha.trim() : ''
      if (!email.includes('@')) return err('InvalidEmail')
      if (password.length < 8) return err('ShortPassword')

      const client = createClient(URL_, ANON, { auth: { persistSession: false, autoRefreshToken: false } })
      const { error } = await client.auth.signUp({
        email,
        password,
        options: captchaToken ? { captchaToken } : {},
      })
      if (error) {
        const message = String(error.message ?? '').toLowerCase()
        if (message.includes('already') || message.includes('registered')) {
          return err('EmailAlreadyRegistered', 400)
        }
        if (message.includes('captcha')) return err('CaptchaFailed', 400)
        console.warn('Duper account registration failed', { name: error.name, message: error.message })
        return err('FailedValidation', 400)
      }
      return empty()
    }
    if (route === 'POST /auth/session/login') {
      const b = await bodyJson(req)
      const client = createClient(URL_, ANON, { auth: { persistSession: false, autoRefreshToken: false } })
      const { data, error } = await client.auth.signInWithPassword({ email: String(b.email ?? '').trim().toLowerCase(), password: String(b.password ?? '') })
      if (error || !data.user) return err('InvalidCredentials', 401)
      const token = hex(crypto.getRandomValues(new Uint8Array(32)))
      const id = ulid()
      const me = await profile(data.user.id)
      const { error: saveError } = await db.from('st_sessions').insert({
        id, token_hash: await sha(token), auth_id: data.user.id, name: String(b.friendly_name ?? 'Android').slice(0, 80),
      })
      if (saveError) return err('InternalError', 500)
      return json({ result: 'Success', _id: id, user_id: me?.id ?? '', token, name: String(b.friendly_name ?? 'Android') })
    }

    if (route === 'POST /auth/session/oauth') {
      const b = await bodyJson(req)
      const accessToken = String(b.access_token ?? '')
      const idToken = String(b.id_token ?? b.idToken ?? '')
      const client = createClient(URL_, ANON, { auth: { persistSession: false, autoRefreshToken: false } })

      let oauthUser: any = null
      if (accessToken) {
        const { data, error } = await client.auth.getUser(accessToken)
        if (!error) oauthUser = data.user
      }
      if (!oauthUser && idToken) {
        const tokenInput: any = { provider: 'google', token: idToken }
        if (b.nonce) tokenInput.nonce = String(b.nonce)
        const { data, error } = await client.auth.signInWithIdToken(tokenInput)
        if (!error) oauthUser = data.user
        else console.error('Google ID-token exchange failed', error)
      }
      if (!oauthUser) return err('InvalidCredentials', 401)

      const providers = oauthUser.app_metadata?.providers ?? []
      const identities = oauthUser.identities ?? []
      const isGoogle = oauthUser.app_metadata?.provider === 'google'
        || providers.includes('google')
        || identities.some((identity: any) => identity.provider === 'google')
      if (!isGoogle) return err('InvalidProvider', 403)

      const token = hex(crypto.getRandomValues(new Uint8Array(32)))
      const id = ulid()
      const me = await profile(oauthUser.id)
      const { error: saveError } = await db.from('st_sessions').insert({
        id,
        token_hash: await sha(token),
        auth_id: oauthUser.id,
        name: String(b.friendly_name ?? 'Android · Google').slice(0, 80),
      })
      if (saveError) return err('InternalError', 500)

      return json({
        result: 'Success',
        _id: id,
        user_id: me?.id ?? '',
        token,
        name: String(b.friendly_name ?? 'Android · Google'),
      })
    }

    // Public display media can be loaded by image components that do not send
    // the app's custom session header. Attachments deliberately stay private.
    if (req.method === 'GET') {
      const mediaParts = path.split('/').filter(Boolean)
      const mediaTag = mediaParts[0]
      const mediaId = mediaParts[1]
      if (mediaId && ['avatars', 'icons', 'banners', 'backgrounds'].includes(mediaTag)) {
        const { data: media } = await db.from('st_files')
          .select('id,tag,object_path,content_type,size')
          .eq('id', mediaId)
          .eq('tag', mediaTag)
          .maybeSingle()
        if (!media) return err('NotFound', 404)

        const { data: blob, error } = await db.storage.from(BUCKET).download(media.object_path)
        if (error || !blob) return err('NotFound', 404)

        return new Response(blob.stream(), {
          headers: {
            'content-type': media.content_type || 'application/octet-stream',
            'content-length': String(media.size),
            'cache-control': 'public, max-age=31536000, immutable',
            'access-control-allow-origin': '*',
          },
        })
      }
    }

    // Authenticated API routes use our opaque session token, never the service key on the client.
    const auth = await session(req.headers.get('x-session-token'))
    if (!auth) return err('InvalidSession', 401)
    const authId = auth.authId
    const me = await profile(authId)
    if (route === 'GET /onboard/hello') return json({ onboarding: !me })
    if (route === 'POST /onboard/complete') {
      const b = await bodyJson(req), name = String(b.username ?? '').trim()
      if (!/^[\p{L}\p{N}_.-]{2,32}$/u.test(name)) return err('InvalidUsername', 400)
      if (me) return err('AlreadyOnboarded', 403)
      const id = ulid(), discriminator = String(1 + Math.floor(Math.random() * 9999)).padStart(4, '0')
      const { error } = await db.from('st_users').insert({ id, auth_id: authId, username: name, discriminator })
      if (error) return err('UsernameTaken', 409)
      await db.from('st_members').upsert({ server_id: SERVER, user_id: id }, { onConflict: 'server_id,user_id' })
      return empty()
    }
    if (!me) return err('NotFound', 404)

    // Stoat Android calls this endpoint during startup to hydrate unread
    // counters. Keep the response shape compatible with ChannelUnreadResponse.
    if (route === 'GET /sync/unreads') {
      const { data, error } = await db.from('st_unreads')
        .select('channel_id,user_id,last_id,mentions')
        .eq('user_id', me.id)
      if (error) {
        console.error('Unread sync failed', error)
        return err('InternalError', 500)
      }
      return json((data ?? []).map((row: any) => ({
        _id: { channel: row.channel_id, user: row.user_id },
        last_id: row.last_id ?? null,
        mentions: row.mentions ?? [],
      })))
    }

    // Per-user settings sync used by Android, desktop and web clients.
    if (route === 'POST /sync/settings/fetch') {
      const body = await bodyJson(req)
      const requested = Array.isArray(body.keys)
        ? [...new Set(body.keys.filter((key: unknown): key is string =>
            typeof key === 'string' && key.length > 0 && key.length <= 128
          ))].slice(0, 100)
        : []
      if (requested.length === 0) return json({})

      const { data, error } = await db.from('st_settings')
        .select('setting_key,setting_value,updated_at')
        .eq('auth_id', authId)
        .in('setting_key', requested)
      if (error) return err('InternalError', 500)

      return json(Object.fromEntries((data ?? []).map((setting: any) => [
        setting.setting_key,
        [Number(setting.updated_at), setting.setting_value],
      ])))
    }

    if (route === 'POST /sync/settings/set') {
      const body = await bodyJson(req)
      const timestamp = Number(url.searchParams.get('timestamp') ?? Date.now())
      if (!Number.isSafeInteger(timestamp) || timestamp < 0) return err('InvalidTimestamp', 400)

      const entries = Object.entries(body).filter(([key, value]) =>
        key.length > 0 && key.length <= 128 &&
        typeof value === 'string' && value.length <= 1_000_000
      )
      if (entries.length === 0) return empty()
      if (entries.length > 100) return err('TooManySettings', 400)

      const keys = entries.map(([key]) => key)
      const { data: current, error: readError } = await db.from('st_settings')
        .select('setting_key,updated_at')
        .eq('auth_id', authId)
        .in('setting_key', keys)
      if (readError) return err('InternalError', 500)

      const revisions = new Map((current ?? []).map((row: any) => [
        row.setting_key,
        Number(row.updated_at),
      ]))
      const writes = entries
        .filter(([key]) => (revisions.get(key) ?? -1) <= timestamp)
        .map(([key, value]) => ({
          auth_id: authId,
          setting_key: key,
          setting_value: value as string,
          updated_at: timestamp,
        }))

      if (writes.length === 0) return empty()
      const { error } = await db.from('st_settings')
        .upsert(writes, { onConflict: 'auth_id,setting_key' })
      return error ? err('InternalError', 500) : empty()
    }

    if (route === 'GET /auth/account') {
      const { data } = await db.auth.admin.getUserById(authId)
      return json({ _id: authId, email: data.user?.email ?? '' })
    }
    if (route === 'GET /auth/mfa') return json({ email_otp: false, trusted_handover: false, email_mfa: false, totp_mfa: false, security_key_mfa: false, recovery_active: false })
    if (route === 'GET /auth/mfa/methods') return json([])
    if (path.startsWith('/auth/mfa/')) return err('MFAUnavailable', 503)
    if (route === 'GET /auth/session/all') {
      const { data } = await db.from('st_sessions').select('id,name').eq('auth_id', authId).order('created_at', { ascending: false })
      return json((data ?? []).map((s: any) => ({ _id: s.id, name: s.name })))
    }
    if (route === 'DELETE /auth/session/all') {
      if (url.searchParams.get('revoke_self') === 'true') await db.from('st_sessions').delete().eq('auth_id', authId)
      else await db.from('st_sessions').delete().eq('auth_id', authId).neq('token_hash', auth.tokenHash)
      return empty()
    }
    if (req.method === 'DELETE' && path.startsWith('/auth/session/')) {
      const id = path.split('/')[3]
      await db.from('st_sessions').delete().eq('auth_id', authId).eq('id', id)
      return empty()
    }
    if (route === 'PATCH /auth/account/change/password' || route === 'PATCH /auth/account/change/email') {
      const b = await bodyJson(req)
      const { data: account } = await db.auth.admin.getUserById(authId)
      const client = createClient(URL_, ANON, { auth: { persistSession: false, autoRefreshToken: false } })
      const { error: verifyError } = await client.auth.signInWithPassword({ email: account.user?.email ?? '', password: String(b.current_password ?? '') })
      if (verifyError) return err('InvalidCredentials', 401)
      if (route.endsWith('/password')) {
        const password = String(b.password ?? '')
        if (password.length < 8) return err('ShortPassword')
        const { error } = await db.auth.admin.updateUserById(authId, { password })
        return error ? err('FailedValidation') : empty()
      }
      const email = String(b.email ?? '').trim().toLowerCase()
      if (!email.includes('@')) return err('InvalidEmail')
      const { error } = await client.auth.updateUser({ email })
      if (error) {
        const message = String(error.message ?? '').toLowerCase()
        if (message.includes('already') || message.includes('registered')) {
          return err('EmailAlreadyRegistered', 409)
        }
        console.warn('Duper email change request failed', { name: error.name, message: error.message })
        return err('FailedValidation', 400)
      }
      return empty()
    }
    if (route === 'POST /auth/account/delete' || route === 'POST /auth/account/disable') {
      if (route.endsWith('/delete')) {
        const { data: ownedServers } = await db.from('st_servers').select('id').eq('owner_id', me.id)
        for (const server of ownedServers ?? []) await db.from('st_servers').delete().eq('id', (server as any).id)
        await db.from('st_relations').delete().or('user_id.eq.' + me.id + ',target_user_id.eq.' + me.id)
        await db.from('st_members').delete().eq('user_id', me.id)
        await db.from('st_channel_recipients').delete().eq('user_id', me.id)
        await db.from('st_sessions').delete().eq('auth_id', authId)
        const { error } = await db.auth.admin.deleteUser(authId)
        return error ? err('FailedValidation', 500) : empty()
      }
      const { error } = await db.auth.admin.updateUserById(authId, { ban_duration: '876000h' })
      if (error) return err('FailedValidation', 500)
      await db.from('st_sessions').delete().eq('auth_id', authId)
      return empty()
    }

    const p = path.split('/').filter(Boolean)

    // Game activity is stored separately from the user's custom status.
    // Only the account owner can publish/clear it; friends can read it.
    if (route === 'POST /game-activity') {
      const b = await bodyJson(req)
      const gameName = String(b.game_name ?? '').trim().slice(0, 80)
      const packageName = String(b.package_name ?? '').trim().slice(0, 255)
      const startedAtMs = typeof b.started_at === 'number'
        ? b.started_at
        : Date.parse(String(b.started_at ?? ''))
      if (
        !gameName ||
        !/^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)+$/.test(packageName) ||
        !Number.isFinite(startedAtMs) ||
        startedAtMs > Date.now() + 60_000 ||
        startedAtMs < Date.now() - 7 * 24 * 60 * 60 * 1000
      ) return err('InvalidFormData')
      const now = new Date().toISOString()
      const { data, error } = await db.from('st_game_activity').upsert({
        user_id: me.id,
        game_name: gameName,
        package_name: packageName,
        started_at: new Date(startedAtMs).toISOString(),
        last_seen_at: now,
      }, { onConflict: 'user_id' })
        .select('user_id,game_name,package_name,started_at,last_seen_at')
        .single()
      if (error) {
        console.error('Game activity publish failed', error)
        return err('InternalError', 500)
      }
      return json({ activity: data })
    }
    if (route === 'DELETE /game-activity') {
      const { error } = await db.from('st_game_activity').delete().eq('user_id', me.id)
      if (error) {
        console.error('Game activity clear failed', error)
        return err('InternalError', 500)
      }
      return empty()
    }
    if (req.method === 'GET' && p[0] === 'game-activity' && p[1] && p.length === 2) {
      const targetUserId = p[1]
      if (targetUserId !== me.id && await relationStatus(me.id, targetUserId) !== 'Friend') {
        return err('NotFound', 404)
      }
      const cutoff = new Date(Date.now() - 180_000).toISOString()
      const { data, error } = await db.from('st_game_activity')
        .select('user_id,game_name,package_name,started_at,last_seen_at')
        .eq('user_id', targetUserId)
        .gt('last_seen_at', cutoff)
        .maybeSingle()
      if (error) {
        console.error('Game activity read failed', error)
        return err('InternalError', 500)
      }
      return json({ activity: data ?? null })
    }
    // Duper community discovery. Only explicitly published servers are visible.
    if (req.method === 'GET' && p[0] === 'discover' && p[1] === 'servers' && p.length === 2) {
      const limit = Math.max(1, Math.min(Number(url.searchParams.get('limit')) || 20, 24))
      const offset = Math.max(0, Math.min(Number(url.searchParams.get('offset')) || 0, 100000))
      const category = String(url.searchParams.get('category') ?? '').trim().toLowerCase()
      const allowedCategories = new Set([
        'gaming', 'anime', 'technology', 'programming', 'education',
        'music', 'entertainment', 'art', 'science', 'community', 'other',
      ])
      const rawSearch = String(url.searchParams.get('q') ?? '').trim()
      const search = rawSearch.replace(/[^\p{L}\p{N} _-]/gu, '').slice(0, 64).trim()
      const sort = String(url.searchParams.get('sort') ?? 'popular') === 'recent' ? 'recent' : 'popular'
      if (category && !allowedCategories.has(category)) return err('InvalidCategory', 400)

      let query = db.from('st_servers')
        .select('id,name,description,icon_id,banner_id,flags,discovery_category,discovery_tags,member_count,discoverable_at', { count: 'exact' })
        .eq('discoverable', true)
        .eq('nsfw', false)
      if (category) query = query.eq('discovery_category', category)
      if (search) query = query.or(
        'name.ilike.%' + search + '%,description.ilike.%' + search + '%,discovery_tags.cs.{"' + search + '"}'
      )
      if (sort === 'recent') query = query.order('discoverable_at', { ascending: false })
      else query = query.order('member_count', { ascending: false }).order('discoverable_at', { ascending: false })
      const { data, count, error } = await query.range(offset, offset + limit - 1)
      if (error) {
        console.error('Community discovery query failed', error)
        return err('InternalError', 500)
      }
      const mediaIds = [...new Set((data ?? []).flatMap((s: any) => [s.icon_id, s.banner_id]).filter((id: unknown): id is string => typeof id === 'string'))]
      const { data: mediaRows } = mediaIds.length
        ? await db.from('st_files').select('id,filename').in('id', mediaIds)
        : { data: [] }
      const filenames = new Map((mediaRows ?? []).map((file: any) => [file.id, file.filename]))
      const items = (data ?? []).map((s: any) => ({
        _id: s.id,
        name: s.name,
        description: s.description ?? '',
        icon: s.icon_id ? { ...resource(s.icon_id, 'icons'), filename: filenames.get(s.icon_id) ?? null } : null,
        banner: s.banner_id ? { ...resource(s.banner_id, 'banners'), filename: filenames.get(s.banner_id) ?? null } : null,
        flags: s.flags ?? 0,
        category: s.discovery_category ?? 'community',
        tags: s.discovery_tags ?? [],
        member_count: Number(s.member_count ?? 0),
        published_at: s.discoverable_at ?? null,
      }))
      const total = count ?? 0
      return json({ items, total, offset, limit, has_more: offset + items.length < total })
    }

    if (req.method === 'GET' && p[0] === 'discover' && p[1] === 'servers' && p[2] && p.length === 3) {
      const { data: server, error } = await db.from('st_servers')
        .select('id,name,description,icon_id,banner_id,flags,discovery_category,discovery_tags,member_count,discoverable_at,default_permissions')
        .eq('id', p[2]).eq('discoverable', true).eq('nsfw', false).maybeSingle()
      if (error || !server) return err('NotFound', 404)
      const mediaIds = [server.icon_id, server.banner_id].filter((id: unknown): id is string => typeof id === 'string')
      const { data: channels } = await db.from('st_channels')
        .select('id,name,description,channel_type,nsfw,default_permissions')
        .eq('server_id', server.id).eq('nsfw', false)
        .order('created_at', { ascending: true }).limit(40)
      const mediaRows = mediaIds.length
        ? (await db.from('st_files').select('id,filename').in('id', mediaIds)).data ?? []
        : []
      const previewChannels = (channels ?? []).filter((channel: any) =>
        channel.channel_type === 'TextChannel' &&
        (applyOverride(toBigInt(server.default_permissions), channel.default_permissions) & (1n << 20n)) !== 0n
      ).slice(0, 12).map((channel: any) => ({ id: channel.id, name: channel.name ?? 'general', description: channel.description ?? null }))
      const filenames = new Map((mediaRows ?? []).map((file: any) => [file.id, file.filename]))
      return json({
        _id: server.id,
        name: server.name,
        description: server.description ?? '',
        icon: server.icon_id ? { ...resource(server.icon_id, 'icons'), filename: filenames.get(server.icon_id) ?? null } : null,
        banner: server.banner_id ? { ...resource(server.banner_id, 'banners'), filename: filenames.get(server.banner_id) ?? null } : null,
        flags: server.flags ?? 0,
        category: server.discovery_category ?? 'community',
        tags: server.discovery_tags ?? [],
        member_count: Number(server.member_count ?? 0),
        published_at: server.discoverable_at ?? null,
        preview_available: previewChannels.length > 0,
        preview_channels: previewChannels,
      })
    }

    if (req.method === 'GET' && p[0] === 'servers' && p[1] && p[2] === 'discovery' && p.length === 3) {
      if (!await canManageServer(me.id, p[1], 1n << 1n)) return err('MissingPermission', 403)
      const { data: server } = await db.from('st_servers')
        .select('discoverable,discovery_category,discovery_tags,discoverable_at')
        .eq('id', p[1]).maybeSingle()
      return server ? json({
        discoverable: !!server.discoverable,
        category: server.discovery_category ?? 'community',
        tags: server.discovery_tags ?? [],
        published_at: server.discoverable_at ?? null,
      }) : err('NotFound', 404)
    }

    if (req.method === 'POST' && p[0] === 'servers' && p[1] && p[2] === 'join' && p.length === 3) {
      const serverId = p[1]
      const { data: server } = await db.from('st_servers')
        .select('*').eq('id', serverId).eq('discoverable', true).eq('nsfw', false).maybeSingle()
      if (!server) return err('NotDiscoverable', 404)
      const { data: banned } = await db.from('st_bans').select('user_id')
        .eq('server_id', serverId).eq('user_id', me.id).maybeSingle()
      if (banned) return err('Banned', 403)

      const { data: existing } = await db.from('st_members').select('user_id')
        .eq('server_id', serverId).eq('user_id', me.id).maybeSingle()
      if (!existing) {
        const { error: joinError } = await db.from('st_members').upsert(
          { server_id: serverId, user_id: me.id },
          { onConflict: 'server_id,user_id', ignoreDuplicates: true }
        )
        if (joinError) {
          console.error('Community join failed', joinError)
          return err('InternalError', 500)
        }
      }
      const [{ data: latestServer }, { data: channels }, { data: joinedMember }] = await Promise.all([
        db.from('st_servers').select('*').eq('id', serverId).single(),
        db.from('st_channels').select('*').eq('server_id', serverId).order('created_at', { ascending: true }),
        db.from('st_members').select('roles,timeout_until').eq('server_id', serverId).eq('user_id', me.id).maybeSingle(),
      ])
      if (!latestServer) return err('NotFound', 404)
      const visibleChannels = filterChannelsVisibleToMember(me.id, latestServer, joinedMember, channels ?? [])
      return json({
        type: 'Server',
        channels: visibleChannels.map((channel: any) => channelObject(channel)),
        server: serverObject(latestServer, visibleChannels),
      })
    }

    if (route === 'GET /users/@me') return json(await userObject(me, me.id))
    if (req.method === 'GET' && p[0] === 'users' && p.length === 2) {
      const { data } = await db.from('st_users').select('*').eq('id', p[1]).maybeSingle()
      return data ? json(await userObject(data, me.id)) : err('NotFound', 404)
    }
    if (req.method === 'PATCH' && p[0] === 'users' && p[1] === '@me' && p.length === 2) {
      const b = await bodyJson(req), update: any = {}, remove = Array.isArray(b.remove) ? b.remove : []
      if ('display_name' in b) update.display_name = b.display_name
      if ('pronouns' in b) update.pronouns = b.pronouns
      if ('status' in b) update.status = b.status
      if ('profile' in b) update.profile = { ...(me.profile ?? {}), ...(b.profile ?? {}) }
      if ('avatar' in b) update.avatar_id = b.avatar
      if (remove.includes('DisplayName')) update.display_name = null
      if (remove.includes('Pronouns')) update.pronouns = null
      if (remove.includes('Avatar')) update.avatar_id = null
      if (remove.includes('Profile')) {
        update.profile = {}
      } else if (remove.includes('ProfileBackground')) {
        const nextProfile = { ...(me.profile ?? {}) }
        delete nextProfile.background
        update.profile = nextProfile
      }
      const { data, error } = await db.from('st_users').update(update).eq('id', me.id).select('*').single()
      if (error) return err('FailedValidation')
      const userClear = [
        ...(remove.includes('DisplayName') ? ['DisplayName'] : []),
        ...(remove.includes('Pronouns') ? ['Pronouns'] : []),
        ...(remove.includes('Avatar') ? ['Avatar'] : []),
      ]
      await publishUserUpdateToContacts(me.id, userClear)
      return json(await userObject(data, me.id))
    }
    if (req.method === 'PATCH' && p[0] === 'users' && p[1] === '@me' && p[2] === 'username') {
      const b = await bodyJson(req)
      const client = createClient(URL_, ANON, { auth: { persistSession: false, autoRefreshToken: false } })
      const { data: account } = await db.auth.admin.getUserById(authId)
      const { error: verifyError } = await client.auth.signInWithPassword({ email: account.user?.email ?? '', password: String(b.password ?? '') })
      if (verifyError) return err('InvalidCredentials', 401)
      const username = String(b.username ?? '').trim()
      if (!/^[\p{L}\p{N}_.-]{2,32}$/u.test(username)) return err('InvalidUsername')
      const { data, error } = await db.from('st_users').update({ username }).eq('id', me.id).select('*').single()
      if (error) return err('UsernameTaken', 409)
      await publishUserUpdateToContacts(me.id)
      return json(await userObject(data, me.id))
    }
    if (req.method === 'GET' && p[0] === 'users' && p[2] === 'profile') {
      const { data } = await db.from('st_users').select('profile').eq('id', p[1]).maybeSingle()
      return data ? json(data.profile ?? {}) : err('NotFound', 404)
    }
    if (req.method === 'GET' && p[0] === 'users' && p[2] === 'mutual') {
      const { data: a } = await db.from('st_members').select('server_id').eq('user_id', me.id)
      const { data: b } = await db.from('st_members').select('server_id').eq('user_id', p[1])
      const shared = (a ?? []).map((x: any) => x.server_id).filter((id: string) => (b ?? []).some((y: any) => y.server_id === id))
      const { data: channels } = await db.from('st_channel_recipients').select('channel_id').eq('user_id', me.id)
      const mutualChannels: string[] = []
      for (const c of channels ?? []) {
        const { data } = await db.from('st_channel_recipients').select('user_id').eq('channel_id', (c as any).channel_id).eq('user_id', p[1]).maybeSingle()
        if (data) mutualChannels.push((c as any).channel_id)
      }
      const { data: relA } = await db.from('st_relations').select('target_user_id').eq('user_id', me.id).eq('status', 'Friend')
      const { data: relB } = await db.from('st_relations').select('target_user_id').eq('user_id', p[1]).eq('status', 'Friend')
      const friends = (relA ?? []).map((x: any) => x.target_user_id).filter((id: string) => (relB ?? []).some((y: any) => y.target_user_id === id))
      return json({ users: friends, servers: shared, channels: mutualChannels })
    }
    if (req.method === 'POST' && p[0] === 'users' && p[1] === 'friend') {
      const b = await bodyJson(req), raw = String(b.username ?? '').trim()
      const match = raw.match(/^(.+?)(?:#(\d{4}))?$/)
      if (!match) return err('NotFound', 404)
      let query = db.from('st_users').select('*').ilike('username', match[1]).neq('id', me.id).limit(5)
      if (match[2]) query = query.eq('discriminator', match[2])
      const { data: found } = await query
      const target = found?.[0]
      if (!target) return err('NotFound', 404)
      const outgoingStatus = await relationStatus(me.id, target.id)
      const incomingStatus = await relationStatus(target.id, me.id)
      if (outgoingStatus === 'Blocked' || incomingStatus === 'Blocked') return err('Blocked', 403)
      const { data: current } = await db.from('st_relations').select('status').eq('user_id', me.id).eq('target_user_id', target.id).maybeSingle()
      if (current?.status === 'Friend') return empty()
      if (current?.status === 'Incoming') {
        await db.from('st_relations').upsert([{ user_id: me.id, target_user_id: target.id, status: 'Friend' }, { user_id: target.id, target_user_id: me.id, status: 'Friend' }], { onConflict: 'user_id,target_user_id' })
        await publishRelationshipPair(me.id, target.id, 'Friend', 'Friend')
      } else {
        await db.from('st_relations').upsert([{ user_id: me.id, target_user_id: target.id, status: 'Outgoing' }, { user_id: target.id, target_user_id: me.id, status: 'Incoming' }], { onConflict: 'user_id,target_user_id' })
        await publishRelationshipPair(me.id, target.id, 'Outgoing', 'Incoming')
      }
      return empty()
    }
    if (p[0] === 'users' && p[2] === 'friend' && p[1]) {
      if (req.method === 'PUT') {
        const { data: r } = await db.from('st_relations').select('status').eq('user_id', me.id).eq('target_user_id', p[1]).maybeSingle()
        if (!r || r.status !== 'Incoming') return err('NotFound', 404)
        await db.from('st_relations').upsert([{ user_id: me.id, target_user_id: p[1], status: 'Friend' }, { user_id: p[1], target_user_id: me.id, status: 'Friend' }], { onConflict: 'user_id,target_user_id' })
        await publishRelationshipPair(me.id, p[1], 'Friend', 'Friend')
        return empty()
      }
      if (req.method === 'DELETE') {
        await db.from('st_relations').delete().eq('user_id', me.id).eq('target_user_id', p[1])
        await db.from('st_relations').delete().eq('user_id', p[1]).eq('target_user_id', me.id)
        await publishRelationshipPair(me.id, p[1], 'None', 'None')
        return empty()
      }
    }
    if (p[0] === 'users' && p[2] === 'block' && p[1]) {
      if (req.method === 'PUT') {
        await db.from('st_relations').delete().eq('user_id', me.id).eq('target_user_id', p[1])
        await db.from('st_relations').delete().eq('user_id', p[1]).eq('target_user_id', me.id)
        await db.from('st_relations').insert({ user_id: me.id, target_user_id: p[1], status: 'Blocked' })
        await publishRelationshipPair(me.id, p[1], 'Blocked', 'None')
        return empty()
      }
      if (req.method === 'DELETE') {
        await db.from('st_relations').delete().eq('user_id', me.id).eq('target_user_id', p[1]).eq('status', 'Blocked')
        await publishRelationshipPair(me.id, p[1], 'None', 'None')
        return empty()
      }
    }
    if (req.method === 'GET' && p[0] === 'users' && p[2] === 'dm') {
      const targetId = p[1]
      if (targetId === me.id) {
        // The Android client opens its private Notes space by requesting a DM to itself.
        // In Stoat this is a SavedMessages channel, not a regular two-person DM.
        const findSavedMessages = () => db.from('st_channels').select('*')
          .eq('channel_type', 'SavedMessages')
          .is('server_id', null)
          .eq('user_id', me.id)
          .order('id', { ascending: true })
          .limit(1)
          .maybeSingle()

        const { data: existingSaved, error: lookupError } = await findSavedMessages()
        if (lookupError) {
          console.error('Saved messages channel lookup failed', lookupError)
          return err('InternalError', 500)
        }

        let savedChannel: any = existingSaved
        if (!savedChannel) {
          const { data: createdSaved, error: createError } = await db.from('st_channels')
            .insert({
              id: ulid(),
              channel_type: 'SavedMessages',
              user_id: me.id,
              owner_id: me.id,
              active: true,
            })
            .select('*')
            .single()

          if (createError) {
            // A second device/request may have created the channel at the same time.
            const { data: racedSaved, error: racedLookupError } = await findSavedMessages()
            if (racedLookupError || !racedSaved) {
              console.error('Saved messages channel creation failed', createError, racedLookupError)
              return err('InternalError', 500)
            }
            savedChannel = racedSaved
          } else {
            savedChannel = createdSaved
          }
        }

        const { error: recipientError } = await db.from('st_channel_recipients')
          .upsert(
            { channel_id: savedChannel.id, user_id: me.id },
            { onConflict: 'channel_id,user_id', ignoreDuplicates: true },
          )
        if (recipientError) {
          console.error('Saved messages recipient setup failed', recipientError)
          return err('InternalError', 500)
        }

        return json(channelObject(savedChannel, [me.id]))
      }

      const { data: target } = await db.from('st_users').select('id').eq('id', targetId).maybeSingle()
      if (!target) return err('NotFound', 404)
      if (await relationStatus(me.id, targetId) === 'Blocked' || await relationStatus(targetId, me.id) === 'Blocked') return err('Blocked', 403)
      const { data: existing } = await db.from('st_channels').select('*').eq('channel_type', 'DirectMessage').is('server_id', null).or('user_id.eq.' + targetId + ',user_id.eq.' + me.id).limit(10)
      for (const c of existing ?? []) {
        const ids = await recipients((c as any).id)
        if (ids.includes(me.id) && ids.includes(targetId)) return json(channelObject(c, ids))
      }
      const id = ulid()
      const { data: created, error } = await db.from('st_channels').insert({ id, channel_type: 'DirectMessage', user_id: targetId, owner_id: me.id, active: true }).select('*').single()
      if (error) return err('InternalError', 500)
      const { error: recipientError } = await db.from('st_channel_recipients')
        .insert([{ channel_id: id, user_id: me.id }, { channel_id: id, user_id: targetId }])
      if (recipientError) {
        await db.from('st_channels').delete().eq('id', id)
        return err('InternalError', 500)
      }
      await publishChannelCreateToUsers(created, [me.id, targetId])
      return json(channelObject(created, [me.id, targetId]))
    }

    // Server membership, members and moderation.
    if (p[0] === 'servers' && p[2] === 'members') {
      const serverId = p[1]
      if (!await membership(me.id, serverId)) return err('NotFound', 404)
      if (req.method === 'GET') {
        if (p[3]) {
          const { data: row, error } = await db.from('st_members').select('*')
            .eq('server_id', serverId).eq('user_id', p[3]).maybeSingle()
          if (error) return err('InternalError', 500)
          return row ? json(memberObject(row)) : err('NotFound', 404)
        }
        // PostgREST caps each response page. Load deterministic 1,000-row pages
        // so the Android member cache and @ autocomplete do not stop at 1,000.
        const rows: any[] = []
        for (let offset = 0; ; offset += 1000) {
          const { data: page, error } = await db.from('st_members').select('*')
            .eq('server_id', serverId)
            .order('joined_at', { ascending: true })
            .order('user_id', { ascending: true })
            .range(offset, offset + 999)
          if (error) {
            console.error('Server member page query failed', serverId, offset, error)
            return err('InternalError', 500)
          }
          rows.push(...(page ?? []))
          if ((page ?? []).length < 1000) break
        }
        const ids = [...new Set(rows.map((x: any) => String(x.user_id)))]
        const users: any[] = []
        for (let i = 0; i < ids.length; i += 250) {
          const { data: userPage, error } = await db.from('st_users').select('*').in('id', ids.slice(i, i + 250))
          if (error) {
            console.error('Server member user lookup failed', serverId, i, error)
            return err('InternalError', 500)
          }
          users.push(...(userPage ?? []))
        }
        return json({ members: rows.map(memberObject), users: await userObjects(users, me.id) })
      }
      if (req.method === 'PATCH' && p[3]) {
        const b = await bodyJson(req), update: any = {}, remove = b.remove ?? []
        const required: bigint[] = []
        if ('nickname' in b || 'pronouns' in b || remove.includes('Nickname')) required.push(1n << 11n)
        if ('avatar' in b || remove.includes('Avatar')) required.push(1n << 12n)
        if ('roles' in b) required.push(1n << 9n)
        if ('timeout' in b || remove.includes('Timeout')) required.push(1n << 8n)
        for (const bit of required) if (!await canManageServer(me.id, serverId, bit)) return err('MissingPermission', 403)

        if ('roles' in b || 'timeout' in b || remove.includes('Timeout')) {
          const { server, actorMember, error: contextError } = await loadServerRoleContext(serverId, me.id)
          if (contextError) {
            console.error('Member hierarchy lookup failed', contextError)
            return err('InternalError', 500)
          }
          if (!server) return err('NotFound', 404)
          const { data: targetMember, error: targetError } = await db.from('st_members')
            .select('roles,timeout_until')
            .eq('server_id', serverId).eq('user_id', p[3]).maybeSingle()
          if (targetError) return err('InternalError', 500)
          if (!targetMember) return err('NotFound', 404)
          if (!canManageMemberByHierarchy(server, me.id, actorMember, p[3], targetMember)) {
            return err('MissingPermission', 403)
          }

          if ('roles' in b) {
            if (!Array.isArray(b.roles) ||
                b.roles.some((roleId: unknown) => typeof roleId !== 'string' || !server.roles?.[roleId]) ||
                new Set(b.roles).size !== b.roles.length) {
              return err('InvalidRoleAssignment', 400)
            }
            const previousRoles = new Set<string>(targetMember.roles ?? [])
            const nextRoles = new Set<string>(b.roles)
            const changedRoles = new Set<string>([
              ...[...previousRoles].filter((roleId) => !nextRoles.has(roleId)),
              ...[...nextRoles].filter((roleId) => !previousRoles.has(roleId)),
            ])
            if (server.owner_id !== me.id) {
              for (const roleId of changedRoles) {
                if (!canManageRoleByHierarchy(server, me.id, actorMember, roleId)) {
                  return err('MissingPermission', 403)
                }
              }
            }
            update.roles = [...nextRoles]
          }
        }

        if ('nickname' in b) update.nickname = b.nickname
        if ('pronouns' in b) update.pronouns = b.pronouns
        if ('avatar' in b) update.avatar_id = b.avatar
        if ('timeout' in b) update.timeout_until = b.timeout
        if (remove.includes('Nickname')) update.nickname = null
        if (remove.includes('Avatar')) update.avatar_id = null
        if (remove.includes('Timeout')) update.timeout_until = null
        const { data, error } = await db.from('st_members').update(update)
          .eq('server_id', serverId).eq('user_id', p[3]).select('*').single()
        if (error) return err('NotFound', 404)
        const memberClear = [
          ...(remove.includes('Nickname') ? ['Nickname'] : []),
          ...(remove.includes('Avatar') ? ['Avatar'] : []),
          ...(remove.includes('Pronouns') ? ['Pronouns'] : []),
        ]
        await publishServerMemberUpdate(data, memberClear)
        return json(memberObject(data))
      }
    }
    if (req.method === 'GET' && p[0] === 'servers' && p[2] === 'members' && p[3]) return err('NotFound', 404)
    if (req.method === 'DELETE' && p[0] === 'servers' && p[2] === 'members' && p[3]) {
      if (!await canManageServer(me.id, p[1], 1n << 6n)) return err('MissingPermission', 403)
      const { server, actorMember, error: contextError } = await loadServerRoleContext(p[1], me.id)
      if (contextError) return err('InternalError', 500)
      if (!server) return err('NotFound', 404)
      const { data: targetMember, error: targetError } = await db.from('st_members')
        .select('roles,timeout_until').eq('server_id', p[1]).eq('user_id', p[3]).maybeSingle()
      if (targetError) return err('InternalError', 500)
      if (!targetMember || !canManageMemberByHierarchy(server, me.id, actorMember, p[3], targetMember)) {
        return err('MissingPermission', 403)
      }
      const { data: removed, error } = await db.from('st_members').delete()
        .eq('server_id', p[1]).eq('user_id', p[3]).select('user_id').maybeSingle()
      if (error) return err('InternalError', 500)
      if (removed) {
        scheduleMemberLifecycleEvents('ServerMemberLeave', p[1], p[3], me.id, 'user_kicked')
      }
      return empty()
    }
    if (p[0] === 'servers' && p[2] === 'bans') {
      const serverId = p[1]
      if (!await membership(me.id, serverId)) return err('NotFound', 404)
      if (req.method === 'GET' && !p[3]) {
        if (!await canManageServer(me.id, serverId, 1n << 7n)) return err('MissingPermission', 403)
        const { data: bans } = await db.from('st_bans').select('*').eq('server_id', serverId)
        const ids = (bans ?? []).map((x: any) => x.user_id)
        const { data: bannedUsers } = ids.length ? await db.from('st_users').select('*').in('id', ids) : { data: [] }
        return json({ users: (await userObjects(bannedUsers ?? [], me.id)).map((u: any) => ({ _id: u._id, username: u.username, discriminator: u.discriminator, avatar: u.avatar })), bans: (bans ?? []).map((b: any) => ({ _id: { server: b.server_id, user: b.user_id }, reason: b.reason })) })
      }
      if (req.method === 'PUT' && p[3]) {
        if (!await canManageServer(me.id, serverId, 1n << 7n)) return err('MissingPermission', 403)
        const { server, actorMember, error: contextError } = await loadServerRoleContext(serverId, me.id)
        if (contextError) return err('InternalError', 500)
        if (!server || p[3] === server.owner_id) return err('MissingPermission', 403)
        const { data: targetMember, error: targetError } = await db.from('st_members')
          .select('roles,timeout_until').eq('server_id', serverId).eq('user_id', p[3]).maybeSingle()
        if (targetError) return err('InternalError', 500)
        if (targetMember && !canManageMemberByHierarchy(server, me.id, actorMember, p[3], targetMember)) {
          return err('MissingPermission', 403)
        }
        if (!targetMember && server.owner_id === p[3]) return err('MissingPermission', 403)
        const b = await bodyJson(req)
        await db.from('st_bans').upsert({ server_id: serverId, user_id: p[3], moderator_id: me.id, reason: b.reason ?? null }, { onConflict: 'server_id,user_id' })
        const { data: removed, error } = await db.from('st_members').delete()
          .eq('server_id', serverId).eq('user_id', p[3]).select('user_id').maybeSingle()
        if (error) return err('InternalError', 500)
        if (removed) {
          scheduleMemberLifecycleEvents('ServerMemberLeave', serverId, p[3], me.id, 'user_banned')
        }
        return empty()
      }
      if (req.method === 'DELETE' && p[3]) {
        if (!await canManageServer(me.id, serverId, 1n << 7n)) return err('MissingPermission', 403)
        await db.from('st_bans').delete().eq('server_id', serverId).eq('user_id', p[3])
        return empty()
      }
    }
    if (req.method === 'PUT' && p[0] === 'servers' && p[2] === 'ack') return empty()

    // Server creation and management.
    if (req.method === 'POST' && route === 'POST /servers/create') {
      const b = await bodyJson(req), serverId = ulid(), channelId = ulid()
      const { data: s, error } = await db.from('st_servers').insert({
        id: serverId, owner_id: me.id, name: String(b.name ?? 'Nuevo servidor').slice(0, 64),
        description: b.description ?? '', roles: {}, categories: [], system_messages: {},
        default_permissions: 7340032, nsfw: b.nsfw ?? false,
      }).select('*').single()
      if (error) return err('InternalError', 500)
      const { data: c, error: cError } = await db.from('st_channels').insert({
        id: channelId, server_id: serverId, name: 'general', channel_type: 'TextChannel', owner_id: me.id,
      }).select('*').single()
      if (cError) return err('InternalError', 500)
      await db.from('st_members').insert({ server_id: serverId, user_id: me.id })
      return json({ ...serverObject(s, [c]), channels: [channelObject(c)] })
    }
    if (p[0] === 'servers' && p[1] && p.length === 2 && req.method === 'PATCH') {
      const id = p[1]
      if (!await canManageServer(me.id, id, 1n << 1n)) return err('MissingPermission', 403)
      const b = await bodyJson(req), update: any = {}, remove = b.remove ?? []
      for (const key of ['name', 'description', 'categories', 'system_messages', 'analytics', 'discoverable', 'nsfw']) if (key in b) update[key] = b[key]
      const { data: currentServer } = await db.from('st_servers').select('discoverable,discoverable_at').eq('id', id).maybeSingle()
      if ('discoverable' in b) {
        if (typeof b.discoverable !== 'boolean') return err('InvalidDiscoverable', 400)
        update.discoverable_at = b.discoverable
          ? (currentServer?.discoverable ? (currentServer.discoverable_at ?? new Date().toISOString()) : new Date().toISOString())
          : null
      }
      if ('discovery_category' in b) {
        const category = String(b.discovery_category ?? '').trim().toLowerCase()
        const allowed = ['gaming', 'anime', 'technology', 'programming', 'education', 'music', 'entertainment', 'art', 'science', 'community', 'other']
        if (!allowed.includes(category)) return err('InvalidCategory', 400)
        update.discovery_category = category
      }
      if ('discovery_tags' in b) {
        if (!Array.isArray(b.discovery_tags) || b.discovery_tags.length > 5) return err('InvalidTags', 400)
        const rawTags = b.discovery_tags as unknown[]
        const tags: string[] = Array.from(new Set(rawTags.map((tag) => String(tag).trim()).filter((tag) => tag.length > 0)))
        if (tags.length > 5 || tags.some((tag) => tag.length > 24 || /[,{}]/.test(tag))) return err('InvalidTags', 400)
        update.discovery_tags = tags
      }
      if ('icon' in b) update.icon_id = b.icon
      if ('banner' in b) update.banner_id = b.banner
      if (remove.includes('Description')) update.description = null
      if (remove.includes('Icon')) update.icon_id = null
      if (remove.includes('Banner')) update.banner_id = null
      const { data, error } = await db.from('st_servers').update(update).eq('id', id).select('*').single()
      if (error) return err('NotFound', 404)
      const serverClear = [
        ...(remove.includes('Description') ? ['Description'] : []),
        ...(remove.includes('Icon') ? ['Icon'] : []),
        ...(remove.includes('Banner') ? ['Banner'] : []),
        ...(remove.includes('Categories') ? ['Categories'] : []),
      ]
      await publishServerUpdate(data, serverClear)
      const { data: cs } = await db.from('st_channels').select('*').eq('server_id', id)
      return json(serverObject(data, cs ?? []))
    }
    if (req.method === 'DELETE' && p[0] === 'servers' && p.length === 2) {
      const id = p[1], { data: s } = await db.from('st_servers').select('owner_id').eq('id', id).maybeSingle()
      if (!s) return err('NotFound', 404)
      if (s.owner_id === me.id) {
        await publishServerDeleteToMembers(id)
        const { error: deleteError } = await db.from('st_servers').delete().eq('id', id)
        if (deleteError) return err('InternalError', 500)
      } else {
        const leaveSilently = url.searchParams.get('leave_silently') === 'true'
        const { data: removed, error } = await db.from('st_members').delete()
          .eq('server_id', id).eq('user_id', me.id).select('user_id').maybeSingle()
        if (error) return err('InternalError', 500)
        if (removed) {
          scheduleMemberLifecycleEvents(
            'ServerMemberLeave', id, me.id, me.id, leaveSilently ? undefined : 'user_left'
          )
        }
      }
      return empty()
    }
    if (req.method === 'POST' && p[0] === 'servers' && p[2] === 'channels') {
      const serverId = p[1]
      if (!serverId || !await canManageServer(me.id, serverId, 1n << 0n)) return err('MissingPermission', 403)
      const b = await bodyJson(req)
      if (b.type === 'Voice') return err('VoiceUnavailable', 503)
      const type = String(b.type ?? 'Text')
      if (type !== 'Text' && type !== 'Forum') return err('InvalidChannelType', 400)
      const id = ulid()
      const { data, error } = await db.from('st_channels').insert({
        id, server_id: serverId, name: String(b.name ?? 'general').trim().slice(0, 64),
        channel_type: type === 'Forum' ? 'ForumChannel' : 'TextChannel',
        owner_id: me.id,
        ...(type === 'Forum' ? {
          forum_tags: [],
          forum_tag_ids: [],
          forum_require_tag: false,
          forum_layout: 'list',
          forum_sort_order: 'activity',
          forum_auto_archive_minutes: 4320,
        } : {}),
      }).select('*').single()
      if (error) return err('InternalError', 500)
      const createdChannel = channelObject(data)
      const { error: channelEventError } = await db.from('st_events').insert({
        event_type: 'ChannelCreate',
        server_id: serverId,
        channel_id: id,
        payload: createdChannel,
      })
      if (channelEventError) console.error('Server channel create event failed', channelEventError)
      return json(createdChannel)
    }

    // Server roles and permission overrides.
    if (p[0] === 'servers' && p[2] === 'roles') {
      const serverId = p[1]
      if (!await canManageServer(me.id, serverId, 1n << 3n)) return err('MissingPermission', 403)
      const { data: s } = await db.from('st_servers').select('*').eq('id', serverId).maybeSingle()
      if (!s) return err('NotFound', 404)
      const roles = { ...(s.roles ?? {}) }
      if (req.method === 'GET' && p[3]) return roles[p[3]] ? json(roles[p[3]]) : err('NotFound', 404)
      if (req.method === 'POST' && !p[3]) {
        const b = await bodyJson(req), id = ulid()
        const ranks = Object.values(roles).map((r: any) => Number(r.rank ?? 0))
        const role = { name: String(b.name ?? 'New role').slice(0, 64), permissions: { a: 0, d: 0 }, colour: null, hoist: false, rank: ranks.length ? Math.max(...ranks) + 1 : 1 }
        roles[id] = role
        const { error } = await db.from('st_servers').update({ roles }).eq('id', serverId)
        if (error) return err('InternalError', 500)
        await publishServerRoleUpdate({ ...s, roles }, id)
        return json({ id, role })
      }
      if (req.method === 'PATCH' && p[3] === 'ranks') {
        const b = await bodyJson(req)
        const currentOrder = Object.keys(roles).sort((left, right) =>
          Number(roles[left]?.rank ?? Number.MAX_VALUE) - Number(roles[right]?.rank ?? Number.MAX_VALUE)
        )
        if (!Array.isArray(b.ranks) || b.ranks.length !== currentOrder.length ||
            new Set(b.ranks).size !== currentOrder.length ||
            b.ranks.some((roleId: unknown) => typeof roleId !== 'string' || !roles[roleId])) {
          return err('InvalidRoleRanks', 400)
        }
        const { data: actorMember, error: actorError } = await db.from('st_members')
          .select('roles').eq('server_id', serverId).eq('user_id', me.id).maybeSingle()
        if (actorError) return err('InternalError', 500)
        if (s.owner_id !== me.id) {
          if (!actorMember) return err('MissingPermission', 403)
          const protectedOrder = currentOrder.filter((roleId) =>
            !canManageRoleByHierarchy(s, me.id, actorMember, roleId)
          )
          const requestedProtectedOrder = b.ranks.slice(0, protectedOrder.length)
          if (protectedOrder.some((roleId, index) => requestedProtectedOrder[index] !== roleId)) {
            return err('MissingPermission', 403)
          }
        }
        for (let i = 0; i < b.ranks.length; i++) roles[b.ranks[i]].rank = i
        const { error: updateError } = await db.from('st_servers').update({ roles }).eq('id', serverId)
        if (updateError) return err('InternalError', 500)
        await publishServerRoleRanksUpdate({ ...s, roles })
        const { data: cs } = await db.from('st_channels').select('*').eq('server_id', serverId)
        return json(serverObject({ ...s, roles }, cs ?? []))
      }
      if (req.method === 'PATCH' && p[3]) {
        if (!roles[p[3]]) return err('NotFound', 404)
        const { data: actorMember, error: actorError } = await db.from('st_members')
          .select('roles').eq('server_id', serverId).eq('user_id', me.id).maybeSingle()
        if (actorError) return err('InternalError', 500)
        if (!canManageRoleByHierarchy(s, me.id, actorMember, p[3])) return err('MissingPermission', 403)
        const b = await bodyJson(req), role = { ...(roles[p[3]] ?? {}) }
        for (const key of ['name', 'colour', 'hoist', 'icon']) if (key in b) role[key] = b[key]
        for (const key of b.remove ?? []) delete role[key.toLowerCase()]
        roles[p[3]] = role
        const { error: roleUpdateError } = await db.from('st_servers').update({ roles }).eq('id', serverId)
        if (roleUpdateError) return err('InternalError', 500)
        await publishServerRoleUpdate({ ...s, roles }, p[3], (b.remove ?? []).filter((field: unknown) => field === 'Colour' || field === 'Icon'))
        return json(role)
      }
      if (req.method === 'DELETE' && p[3]) {
        const { data: actorMember, error: actorError } = await db.from('st_members')
          .select('roles').eq('server_id', serverId).eq('user_id', me.id).maybeSingle()
        if (actorError) return err('InternalError', 500)
        if (!canManageRoleByHierarchy(s, me.id, actorMember, p[3])) return err('MissingPermission', 403)
        delete roles[p[3]]
        const { error: roleDeleteError } = await db.from('st_servers').update({ roles }).eq('id', serverId)
        if (roleDeleteError) return err('InternalError', 500)
        const { data: members, error: membersError } = await db.from('st_members')
          .select('*').eq('server_id', serverId)
        if (membersError) return err('InternalError', 500)
        for (const m of members ?? []) {
          const previousRoles = Array.isArray((m as any).roles) ? (m as any).roles : []
          const next = previousRoles.filter((x: string) => x !== p[3])
          if (next.length !== previousRoles.length) {
            const { data: updatedMember, error: memberUpdateError } = await db.from('st_members')
              .update({ roles: next })
              .eq('server_id', serverId)
              .eq('user_id', (m as any).user_id)
              .select('*')
              .single()
            if (memberUpdateError || !updatedMember) return err('InternalError', 500)
            await publishServerMemberUpdate(updatedMember)
          }
        }
        await publishServerRoleDelete(serverId, p[3])
        return empty()
      }
    }
    if (p[0] === 'servers' && p[2] === 'permissions' && p[3]) {
      const sid = p[1]
      if (!await canManageServer(me.id, sid, 1n << 2n)) return err('MissingPermission', 403)
      const { server: s, actorMember, error: contextError } = await loadServerRoleContext(sid, me.id)
      if (contextError) return err('InternalError', 500)
      if (!s || !actorMember && s.owner_id !== me.id) return err('NotFound', 404)
      const b = await bodyJson(req)
      const allowedMask = actorManageablePermissionMask(s, me.id, actorMember)
      if (req.method === 'PUT' && p[3] === 'default') {
        const raw = Number(b.permissions ?? 0)
        if (!Number.isSafeInteger(raw) || raw < 0 || (BigInt(raw) & ~allowedMask) !== 0n) {
          return err('MissingPermission', 403)
        }
        const { data, error } = await db.from('st_servers').update({ default_permissions: raw }).eq('id', sid).select('*').single()
        if (error) return err('InternalError', 500)
        await publishServerUpdate(data)
        const { data: cs } = await db.from('st_channels').select('*').eq('server_id', sid)
        return json(serverObject(data, cs ?? []))
      }
      if (req.method === 'PUT') {
        const roles = { ...(s.roles ?? {}) }
        if (!roles[p[3]]) return err('NotFound', 404)
        if (!canManageRoleByHierarchy(s, me.id, actorMember, p[3])) return err('MissingPermission', 403)
        const allow = Number(b.permissions?.allow ?? 0)
        const deny = Number(b.permissions?.deny ?? 0)
        if (!Number.isSafeInteger(allow) || allow < 0 ||
            !Number.isSafeInteger(deny) || deny < 0 ||
            ((BigInt(allow) | BigInt(deny)) & ~allowedMask) !== 0n) {
          return err('MissingPermission', 403)
        }
        roles[p[3]] = { ...roles[p[3]], permissions: { a: allow, d: deny } }
        const { error: updateError } = await db.from('st_servers').update({ roles }).eq('id', sid)
        if (updateError) return err('InternalError', 500)
        const { data: cs } = await db.from('st_channels').select('*').eq('server_id', sid)
        const { data: latest, error: latestError } = await db.from('st_servers').select('*').eq('id', sid).single()
        if (latestError || !latest) return err('InternalError', 500)
        await publishServerRoleUpdate(latest, p[3])
        return json(serverObject(latest, cs ?? []))
      }
    }

    // Channels and direct/group messages.
    if (req.method === 'POST' && route === 'POST /channels/create') {
      const b = await bodyJson(req)
      const requestedUsers = Array.isArray(b.users)
        ? b.users.filter((userId: unknown): userId is string =>
            typeof userId === 'string' && userId.length > 0
          )
        : []
      const ids = [...new Set([me.id, ...requestedUsers])]
      if (ids.length < 2 || ids.length > 50) return err('InvalidFormData', 400)

      const { data: validUsers, error: usersError } = await db.from('st_users')
        .select('id').in('id', ids)
      if (usersError) return err('InternalError', 500)
      if ((validUsers ?? []).length !== ids.length) return err('InvalidFormData', 400)

      const id = ulid()
      const { data: c, error } = await db.from('st_channels').insert({
        id, name: String(b.name ?? 'Group').trim().slice(0, 64) || 'Group',
        channel_type: 'Group', owner_id: me.id, recipients: ids, active: true,
      }).select('*').single()
      if (error) return err('InternalError', 500)

      const { error: recipientError } = await db.from('st_channel_recipients')
        .insert(ids.map(userId => ({ channel_id: id, user_id: userId })))
      if (recipientError) {
        await db.from('st_channels').delete().eq('id', id)
        console.error('Group recipient creation failed', recipientError)
        return err('InternalError', 500)
      }
      await publishChannelCreateToUsers(c, ids)
      return json(channelObject(c, ids))
    }
    if (p[0] === 'channels' && p[1] && p[2] === 'recipients' && p[3]) {
      const channelId = p[1], c = await canReadChannel(me.id, channelId)
      if (!c || c.channel_type !== 'Group') return err('NotFound', 404)
      if (req.method === 'PUT') {
        if (c.owner_id !== me.id) return err('MissingPermission', 403)
        const { data: target } = await db.from('st_users').select('id').eq('id', p[3]).maybeSingle()
        if (!target) return err('NotFound', 404)
        const currentRecipients = await recipients(channelId)
        if (currentRecipients.includes(p[3])) return empty()
        if (currentRecipients.length >= 50) {
          return err('GroupFull', 400)
        }
        const { error } = await db.from('st_channel_recipients')
          .upsert({ channel_id: channelId, user_id: p[3] }, { onConflict: 'channel_id,user_id' })
        if (error) return err('InternalError', 500)
        const updatedRecipients = [...new Set([...currentRecipients, p[3]])]
        const { data: updatedChannel, error: channelError } = await db.from('st_channels')
          .update({ active: true }).eq('id', channelId).select('*').single()
        if (channelError || !updatedChannel) return err('InternalError', 500)
        await publishChannelCreateToUsers(updatedChannel, [p[3]])
        await publishChannelUpdate({ ...updatedChannel, recipients: updatedRecipients })
        return empty()
      }
      if (req.method === 'DELETE') {
        if (p[3] !== me.id && c.owner_id !== me.id) return err('MissingPermission', 403)
        const { error } = await db.from('st_channel_recipients')
          .delete().eq('channel_id', channelId).eq('user_id', p[3])
        if (error) return err('InternalError', 500)

        const remaining = await recipients(channelId)
        if (remaining.length === 0) {
          const { error: inactiveError } = await db.from('st_channels')
            .update({ active: false }).eq('id', channelId)
          if (inactiveError) return err('InternalError', 500)
          await publishChannelDeleteToUser(channelId, p[3])
        } else {
          const ownerId = p[3] === c.owner_id ? remaining[0] : c.owner_id
          const { data: updatedChannel, error: channelError } = await db.from('st_channels')
            .update({ owner_id: ownerId, active: true }).eq('id', channelId).select('*').single()
          if (channelError || !updatedChannel) return err('InternalError', 500)
          await publishChannelDeleteToUser(channelId, p[3])
          await publishChannelUpdate({ ...updatedChannel, recipients: remaining })
        }
        return empty()
      }
    }
    if (p[0] === 'channels' && p[1] && p[2] === 'members' && req.method === 'GET') {
      const c = await canReadChannel(me.id, p[1])
      if (!c) return err('NotFound', 404)
      const ids = await recipients(p[1])
      const { data: members } = ids.length ? await db.from('st_users').select('*').in('id', ids) : { data: [] }
      return json(await userObjects(members ?? [], me.id))
    }
    // Follow/unfollow a single forum discussion. Membership and channel access
    // are checked before every read or mutation.
    if (p[0] === 'channels' && p[1] && p[2] === 'follow' && p.length === 3) {
      const channel = await canReadChannel(me.id, p[1])
      if (!channel || !channel.parent_id) return err('NotFound', 404)
      if (req.method === 'GET') {
        const { data, error } = await db.from('st_forum_post_followers')
          .select('user_id').eq('channel_id', p[1]).eq('user_id', me.id).maybeSingle()
        if (error) return err('InternalError', 500)
        return json({ followed: !!data })
      }
      if (req.method === 'PUT') {
        const { error } = await db.from('st_forum_post_followers')
          .upsert({ channel_id: p[1], user_id: me.id }, { onConflict: 'channel_id,user_id' })
        return error ? err('InternalError', 500) : empty()
      }
      if (req.method === 'DELETE') {
        const { error } = await db.from('st_forum_post_followers')
          .delete().eq('channel_id', p[1]).eq('user_id', me.id)
        return error ? err('InternalError', 500) : empty()
      }
    }
    // Voice calls remain unavailable while this feature is in maintenance.
    if (req.method === 'POST' && p[0] === 'channels' && p[2] === 'join_call') {
      return err('VoiceUnavailable', 503)
    }

    // Forum channels keep their posts as child text channels, preserving the normal
    // message, attachment, reaction, mention and realtime pipelines for every discussion.
    if (p[0] === 'channels' && p[1] && p[2] === 'posts' && p.length === 3) {
      const access = await getChannelAccess(me.id, p[1])
      if (!access || access.channel.channel_type !== 'ForumChannel') return err('NotFound', 404)
      const forum = access.channel

      if (req.method === 'GET') {
        const archivedView = url.searchParams.get('archived') === 'true'
        const queryText = String(url.searchParams.get('q') ?? '').trim().slice(0, 100)
        const tagIds = [...new Set(String(url.searchParams.get('tags') ?? '')
          .split(',').map((value) => value.trim()).filter(Boolean))].slice(0, 10)
        const sort = String(url.searchParams.get('sort') ?? forum.forum_sort_order ?? 'activity')
        if (sort !== 'activity' && sort !== 'created') return err('InvalidForumSort', 400)
        const limit = Math.max(1, Math.min(Number(url.searchParams.get('limit')) || 50, 50))
        const offset = Math.max(0, Math.min(Number(url.searchParams.get('offset')) || 0, 100000))

        // Archive idle, unlocked posts lazily when the forum is opened.
        if (!archivedView) {
          const minutes = Math.max(60, Math.min(Number(forum.forum_auto_archive_minutes) || 4320, 10080))
          const cutoff = new Date(Date.now() - minutes * 60_000).toISOString()
          const { error: archiveError } = await db.from('st_channels')
            .update({ archived: true, archived_at: new Date().toISOString() })
            .eq('parent_id', forum.id).eq('archived', false).eq('locked', false)
            .eq('forum_pinned', false)
            .lt('last_activity_at', cutoff)
          if (archiveError) console.error('Forum auto-archive failed', archiveError)
        }

        let postsQuery = db.from('st_channels').select('*')
          .eq('parent_id', forum.id).eq('archived', archivedView)
          .order('forum_pinned', { ascending: false })
          .order(sort === 'created' ? 'created_at' : 'last_activity_at', { ascending: false })
          .order('id', { ascending: false })
          .range(offset, offset + limit - 1)
        if (queryText) postsQuery = postsQuery.ilike('name', '%' + queryText.replace(/[%_]/g, '') + '%')
        if (tagIds.length) postsQuery = postsQuery.contains('forum_tag_ids', tagIds)

        const { data: posts, error } = await postsQuery
        if (error) {
          console.error('Forum post list failed', error)
          return err('InternalError', 500)
        }
        const rows = posts ?? []
        const starterIds = [...new Set(rows.map((post: any) => post.starter_message_id).filter(Boolean))]
        const postChannelIds = rows.map((post: any) => post.id)
        const lastReplyIds = [...new Set(rows
          .map((post: any) => post.last_message_id)
          .filter((id: any) => typeof id === 'string' && id.length > 0 && !starterIds.includes(id)))]

        const [{ data: starterRows }, { data: lastReplyRows }, { data: imageReplyRows }, { data: followedRows }] = await Promise.all([
          starterIds.length
            ? db.from('st_messages').select('*').in('id', starterIds)
            : Promise.resolve({ data: [] }),
          lastReplyIds.length
            ? db.from('st_messages').select('*').in('id', lastReplyIds)
            : Promise.resolve({ data: [] }),
          // Forum cards need their first image-bearing reply even when newer
          // replies contain only text. Query attachment-bearing messages only;
          // this preserves gallery thumbnails without scanning every reply.
          postChannelIds.length
            ? db.from('st_messages').select('*').in('channel_id', postChannelIds)
              .neq('attachments', '[]')
              .order('created_at', { ascending: true })
              .limit(500)
            : Promise.resolve({ data: [] }),
          postChannelIds.length
            ? db.from('st_forum_post_followers').select('channel_id')
              .eq('user_id', me.id).in('channel_id', postChannelIds)
            : Promise.resolve({ data: [] }),
        ])

        // The exact last_message_id gives us the latest reply without scanning
        // all messages, while the narrow attachment query locates preview media.
        const uniqueMessageRows = new Map<string, any>()
        for (const row of [...(starterRows ?? []), ...(lastReplyRows ?? []), ...(imageReplyRows ?? [])]) {
          if (row?.id) uniqueMessageRows.set(String(row.id), row)
        }
        const hydratedForumMessages = await hydrateMessagePolls(
          [...uniqueMessageRows.values()],
          me.id,
        )
        const messageMap = new Map(hydratedForumMessages.map((message: any) => [message._id, message]))
        const authorIds = [...new Set([
          ...rows.map((post: any) => post.owner_id),
          ...(lastReplyRows ?? []).map((message: any) => message.author_id),
        ].filter((id: any) => typeof id === 'string' && id.length > 0))]
        const { data: authorUsers } = authorIds.length
          ? await db.from('st_users').select('*').in('id', authorIds)
          : { data: [] }
        const hydratedAuthors = await userObjects(authorUsers ?? [], me.id)
        const authorMap = new Map((hydratedAuthors ?? []).map((user: any) => [user._id, user]))
        const followedIds = new Set((followedRows ?? []).map((row: any) => String(row.channel_id)))
        const hasImage = (message: any) => (message?.attachments ?? []).some((attachment: any) => {
          const mime = String(attachment.content_type ?? attachment.contentType ?? '').toLowerCase()
          return mime.startsWith('image/') || attachment.metadata?.type === 'Image'
        })
        const starterIdSet = new Set(starterIds)
        const imagePreviewByPost = new Map<string, any>()
        for (const rawMessage of imageReplyRows ?? []) {
          const message = messageMap.get(rawMessage.id)
          if (!message || starterIdSet.has(message._id)) continue
          if (hasImage(message) && !imagePreviewByPost.has(String(message.channel))) {
            imagePreviewByPost.set(String(message.channel), message)
          }
        }
        return json(rows.map((post: any) => {
          const starter = messageMap.get(post.starter_message_id) ?? null
          const lastMessage = messageMap.get(post.last_message_id) ?? null
          const lastReply = lastMessage && lastMessage._id !== post.starter_message_id
            ? lastMessage
            : null
          return {
            channel: channelObject(post),
            starter,
            preview: imagePreviewByPost.get(String(post.id)) ?? null,
            author: authorMap.get(post.owner_id) ?? null,
            last_reply: lastReply,
            last_reply_author: lastReply?.author ? authorMap.get(lastReply.author) ?? null : null,
            reply_count: Math.max(0, Number(post.message_count ?? 0) - 1),
            tag_ids: post.forum_tag_ids ?? [],
            archived: !!post.archived,
            locked: !!post.locked,
            pinned: !!post.forum_pinned,
            followed: followedIds.has(String(post.id)),
            default_reaction_emoji: forum.default_reaction_emoji ?? null,
            created_at: post.created_at,
            last_activity_at: post.last_activity_at,
          }
        }))
      }

      if (req.method === 'POST') {
        if ((access.permissions & (1n << 22n)) === 0n) return err('MissingPermission', 403)
        const b = await bodyJson(req)
        const title = String(b.title ?? '').trim()
        const content = String(b.content ?? '').trim()
        if (!title || title.length > 100) return err('InvalidForumTitle', 400)
        if (content.length > 2000) return err('MessageTooLong', 400)
        const availableTags = Array.isArray(forum.forum_tags) ? forum.forum_tags : []
        const requestedTags = [...new Set((Array.isArray(b.tag_ids) ? b.tag_ids : [])
          .filter((id: unknown) => typeof id === 'string'))] as string[]
        if (requestedTags.length > 5 || requestedTags.some((id) =>
          !availableTags.some((tag: any) => tag?.id === id)
        )) return err('InvalidForumTags', 400)
        const canManageForum = (access.permissions & (1n << 0n)) !== 0n
        if (requestedTags.some((id) =>
          availableTags.some((tag: any) => tag?.id === id && tag?.moderated === true) && !canManageForum
        )) return err('MissingPermission', 403)
        if (forum.forum_require_tag && requestedTags.length === 0) return err('ForumTagRequired', 400)

        if (Array.isArray(b.attachments) && b.attachments.some((id: unknown) =>
          typeof id !== 'string' || id.length === 0 || id.length > 26
        )) return err('InvalidAttachments', 400)
        const attachments = [...new Set((Array.isArray(b.attachments) ? b.attachments : []) as string[])]
        if (attachments.length > 10) return err('TooManyAttachments', 400)
        if (attachments.length && (access.permissions & (1n << 27n)) === 0n) return err('MissingPermission', 403)
        if (attachments.length) {
          const { data: ownedFiles, error: ownershipError } = await db.from('st_files')
            .select('id')
            .in('id', attachments)
            .eq('tag', 'attachments')
            .eq('owner_id', me.id)
          if (ownershipError) {
            console.error('Forum post attachment ownership check failed', ownershipError)
            return err('InternalError', 500)
          }
          const ownedIds = new Set((ownedFiles ?? []).map((file: any) => String(file.id)))
          if (attachments.some((id) => !ownedIds.has(id))) return err('InvalidAttachments', 400)
        }

        const threadId = ulid()
        const starterId = ulid()
        const now = new Date().toISOString()
        const { data: thread, error: threadError } = await db.from('st_channels').insert({
          id: threadId,
          server_id: forum.server_id,
          parent_id: forum.id,
          channel_type: 'TextChannel',
          name: title,
          owner_id: me.id,
          description: null,
          forum_tag_ids: requestedTags,
          forum_pinned: false,
          forum_pinned_at: null,
          archived: false,
          locked: false,
          starter_message_id: starterId,
          message_count: 0,
          last_activity_at: now,
        }).select('*').single()
        if (threadError || !thread) {
          console.error('Forum post channel creation failed', threadError)
          return err('InternalError', 500)
        }
        const messageRow = {
          id: starterId,
          channel_id: threadId,
          author_id: me.id,
          content: content || null,
          nonce: null,
          replies: [],
          attachments: attachments.map((id: string) => ({ _id: id, tag: 'attachments' })),
          embeds: [],
          mentions: [...new Set((content.match(/<@([A-Z0-9]{26})>/g) ?? []).map((value: string) => value.slice(2, -1)))],
        }
        const { data: starter, error: starterError } = await db.from('st_messages').insert(messageRow).select('*').single()
        if (starterError || !starter) {
          await db.from('st_channels').delete().eq('id', threadId)
          console.error('Forum starter message creation failed', starterError)
          return err('InternalError', 500)
        }
        await db.from('st_channels').update({
          starter_message_id: starterId,
          last_message_id: starterId,
          message_count: 1,
          last_activity_at: starter.created_at ?? now,
        }).eq('id', threadId)
        // The author automatically follows their new discussion, matching
        // Discord's post notification behavior.
        await db.from('st_forum_post_followers')
          .upsert({ channel_id: threadId, user_id: me.id }, { onConflict: 'channel_id,user_id' })
        queueMessagePush(thread, starter)
        const { data: author } = await db.from('st_users').select('*').eq('id', me.id).maybeSingle()
        const [mappedAuthor] = await userObjects(author ? [author] : [], me.id)
        const createdThread = {
          ...thread,
          starter_message_id: starterId,
          last_message_id: starterId,
          message_count: 1,
          last_activity_at: starter.created_at ?? now,
          forum_tag_ids: requestedTags,
        }
        const [hydratedStarter] = await hydrateMessagePolls([starter], me.id)
        const createdChannel = channelObject(createdThread)
        const { error: channelEventError } = await db.from('st_events').insert({
          event_type: 'ChannelCreate',
          server_id: thread.server_id,
          channel_id: threadId,
          payload: createdChannel,
        })
        if (channelEventError) console.error('Forum post channel create event failed', channelEventError)
        await publishMessageRealtime('Message', thread, starter)
        return json({
          channel: createdChannel,
          starter: hydratedStarter ?? messageObject(starter),
          preview: null,
          author: mappedAuthor ?? null,
          reply_count: 0,
          tag_ids: requestedTags,
          archived: false,
          locked: false,
          pinned: false,
          created_at: thread.created_at ?? now,
          last_activity_at: starter.created_at ?? now,
        })
      }
    }

    if (p[0] === 'channels' && p[1] && p.length === 2 && req.method === 'GET') {
      const c = await canReadChannel(me.id, p[1])
      return c ? json(channelObject(c, await recipients(c.id))) : err('NotFound', 404)
    }
    if (p[0] === 'channels' && p[1] && p.length === 2 && req.method === 'PATCH') {
      const c = await canReadChannel(me.id, p[1])
      if (!c) return err('NotFound', 404)
      const b = await bodyJson(req), update: any = {}, remove = b.remove ?? []
      const canManageChannel = !!c.server_id && await canManageServer(me.id, c.server_id, 1n << 0n)
      let canEditOwnForumPost = false
      if (c.parent_id && c.starter_message_id) {
        const { data: starter } = await db.from('st_messages').select('author_id')
          .eq('id', c.starter_message_id).eq('channel_id', c.id).maybeSingle()
        canEditOwnForumPost = starter?.author_id === me.id
      }
      if (c.server_id && !canManageChannel && !(c.parent_id && canEditOwnForumPost)) return err('MissingPermission', 403)
      if (!c.server_id && c.owner_id !== me.id) return err('MissingPermission', 403)
      if (c.parent_id && !canManageChannel) {
        const ownPostFields = new Set(['name', 'archived', 'forum_tag_ids'])
        if (Object.keys(b).some((key) => !ownPostFields.has(key)) || remove.length > 0) {
          return err('MissingPermission', 403)
        }
      }

      for (const key of ['name', 'description', 'nsfw', 'slowmode']) if (key in b) update[key] = b[key]
      if ('icon' in b) update.icon_id = b.icon
      if (remove.includes('Description')) update.description = null
      if (remove.includes('Icon')) update.icon_id = null

      if ('archived' in b || 'locked' in b || 'forum_tag_ids' in b || 'forum_pinned' in b) {
        if (!c.parent_id) return err('InvalidForumPost', 400)
        if (('locked' in b || 'forum_pinned' in b) && !canManageChannel) return err('MissingPermission', 403)
        if ('archived' in b && !canManageChannel && !canEditOwnForumPost) return err('MissingPermission', 403)
        if ('forum_pinned' in b) {
          if (typeof b.forum_pinned !== 'boolean') return err('InvalidForumPinState', 400)
          if (b.forum_pinned) {
            // Discord keeps one pinned forum post; pinning another replaces it.
            const { error: previousPinError } = await db.from('st_channels')
              .update({ forum_pinned: false, forum_pinned_at: null })
              .eq('parent_id', c.parent_id)
              .eq('forum_pinned', true)
              .neq('id', c.id)
            if (previousPinError) {
              console.error('Replacing pinned forum post failed', previousPinError)
              return err('InternalError', 500)
            }
          }
          update.forum_pinned = b.forum_pinned
          update.forum_pinned_at = b.forum_pinned ? new Date().toISOString() : null
        }
        if ('archived' in b) {
          if (typeof b.archived !== 'boolean') return err('InvalidForumArchiveState', 400)
          const remainsLocked = typeof b.locked === 'boolean' ? b.locked : c.locked === true
          if (b.archived === false && remainsLocked && !canManageChannel) return err('ThreadLocked', 403)
          update.archived = b.archived
          update.archived_at = b.archived ? new Date().toISOString() : null
          if (b.archived === false && remainsLocked && canManageChannel) {
            // Moderators can reopen a closed Discord forum post in one action.
            update.locked = false
          }
          if (b.archived) {
            // Like Discord, archiving a pinned forum post removes its pin.
            update.forum_pinned = false
            update.forum_pinned_at = null
          }
        }
        if ('locked' in b) {
          if (typeof b.locked !== 'boolean') return err('InvalidForumLockState', 400)
          update.locked = b.locked
          if (b.locked) {
            update.archived = true
            update.archived_at = new Date().toISOString()
            update.forum_pinned = false
            update.forum_pinned_at = null
          }
        }
        if ('forum_tag_ids' in b) {
          const { data: parent } = await db.from('st_channels')
            .select('forum_tags,forum_require_tag')
            .eq('id', c.parent_id).maybeSingle()
          if (!parent) return err('InvalidForumPost', 400)
          const allowedTags = Array.isArray(parent.forum_tags) ? parent.forum_tags : []
          const ids = [...new Set((Array.isArray(b.forum_tag_ids) ? b.forum_tag_ids : [])
            .filter((id: unknown) => typeof id === 'string'))] as string[]
          if (ids.length > 5 || ids.some((id) => !allowedTags.some((tag: any) => tag?.id === id))) {
            return err('InvalidForumTags', 400)
          }
          if (ids.some((id) =>
            allowedTags.some((tag: any) => tag?.id === id && tag?.moderated === true) && !canManageChannel
          )) return err('MissingPermission', 403)
          if (parent.forum_require_tag && ids.length === 0) return err('ForumTagRequired', 400)
          update.forum_tag_ids = ids
        }
      }

      if (c.channel_type === 'ForumChannel') {
        if (!canManageChannel) return err('MissingPermission', 403)
        for (const key of ['forum_guidelines', 'forum_require_tag', 'forum_layout', 'forum_sort_order',
          'forum_auto_archive_minutes', 'default_reaction_emoji']) {
          if (key in b) update[key] = b[key]
        }
        if ('forum_tags' in b) {
          if (!Array.isArray(b.forum_tags) || b.forum_tags.length > 20) return err('InvalidForumTags', 400)
          const tags: any[] = []
          const ids = new Set<string>()
          for (const raw of b.forum_tags) {
            if (!raw || typeof raw !== 'object') return err('InvalidForumTags', 400)
            const id = String(raw.id ?? '')
            const name = String(raw.name ?? '').trim()
            if (!/^[A-Z0-9]{26}$/.test(id) || !name || name.length > 20 || ids.has(id)) return err('InvalidForumTags', 400)
            if (raw.emoji_id != null && raw.emoji_name != null) return err('InvalidForumTags', 400)
            if (raw.emoji_id != null &&
              (typeof raw.emoji_id !== 'string' || raw.emoji_id.length > 128)) {
              return err('InvalidForumTags', 400)
            }
            if (raw.emoji_name != null &&
              (typeof raw.emoji_name !== 'string' || raw.emoji_name.length > 64)) {
              return err('InvalidForumTags', 400)
            }
            ids.add(id)
            const tag: any = { id, name, moderated: raw.moderated === true }
            const emojiId = typeof raw.emoji_id === 'string' ? raw.emoji_id.trim() : ''
            const emojiName = typeof raw.emoji_name === 'string' ? raw.emoji_name.trim() : ''
            if (emojiId) tag.emoji_id = emojiId
            if (emojiName) tag.emoji_name = emojiName
            tags.push(tag)
          }
          update.forum_tags = tags
        }
        if ('forum_guidelines' in b && (typeof b.forum_guidelines !== 'string' || b.forum_guidelines.length > 4096)) return err('InvalidForumGuidelines', 400)
        if ('forum_require_tag' in b && typeof b.forum_require_tag !== 'boolean') return err('InvalidForumTagRequirement', 400)
        if ('forum_layout' in b && !['list', 'gallery'].includes(String(b.forum_layout))) return err('InvalidForumLayout', 400)
        if ('forum_sort_order' in b && !['activity', 'created'].includes(String(b.forum_sort_order))) return err('InvalidForumSort', 400)
        if ('forum_auto_archive_minutes' in b && ![60, 1440, 4320, 10080].includes(Number(b.forum_auto_archive_minutes))) return err('InvalidForumArchiveDuration', 400)
        if ('default_reaction_emoji' in b && b.default_reaction_emoji != null &&
          (typeof b.default_reaction_emoji !== 'string' || b.default_reaction_emoji.length > 64)) return err('InvalidForumReaction', 400)
      }

      const { data, error } = await db.from('st_channels').update(update).eq('id', p[1]).select('*').single()
      if (error?.code === '23505' && 'forum_pinned' in update) return err('ForumPinAlreadyExists', 409)
      if (error) return err('InternalError', 500)
      const channelClear = [
        ...(remove.includes('Icon') ? ['Icon'] : []),
        ...(remove.includes('Description') ? ['Description'] : []),
      ]
      await publishChannelUpdate(data, channelClear)
      return json(channelObject(data, await recipients(data.id)))
    }
    if (p[0] === 'channels' && p[2] === 'permissions' && p[3]) {
      if (req.method !== 'PUT') return err('MethodNotAllowed', 405)
      const access = await getChannelAccess(me.id, p[1])
      const c = access?.channel
      const managePermissionsBit = 1n << 2n
      if (!access || !c?.server_id || (access.permissions & managePermissionsBit) === 0n) {
        return err('MissingPermission', 403)
      }

      const { server, actorMember, error: contextError } =
        await loadServerRoleContext(String(c.server_id), me.id)
      if (contextError) {
        console.error('Channel permission hierarchy lookup failed', contextError)
        return err('InternalError', 500)
      }
      if (!server || (server.owner_id !== me.id && !actorMember)) return err('NotFound', 404)

      // Channel settings are gated by this channel's effective permissions, matching the editor UI.
      // Administrator is server-wide and is never meaningful as a channel override.
      const allowedMask = access.permissions & ALL_SAFE_PERMISSIONS & ~ADMINISTRATOR_PERMISSION
      const b = await bodyJson(req)
      const rawPermissions = b.permissions ?? {}
      const allow = typeof rawPermissions === 'number' || typeof rawPermissions === 'string'
        ? Number(rawPermissions)
        : Number(rawPermissions?.a ?? rawPermissions?.allow ?? 0)
      const deny = typeof rawPermissions === 'number' || typeof rawPermissions === 'string'
        ? 0
        : Number(rawPermissions?.d ?? rawPermissions?.deny ?? 0)
      if (!Number.isSafeInteger(allow) || allow < 0 ||
          !Number.isSafeInteger(deny) || deny < 0 ||
          ((BigInt(allow) | BigInt(deny)) & ~allowedMask) !== 0n) {
        return err('MissingPermission', 403)
      }

      if (p[3] === 'default') {
        const override = { a: allow, d: deny }
        const { error: updateError } = await db.from('st_channels')
          .update({ default_permissions: override }).eq('id', p[1])
        if (updateError) {
          console.error('Default channel permissions update failed', updateError)
          return err('InternalError', 500)
        }
      } else {
        if (!server.roles?.[p[3]]) return err('NotFound', 404)
        if (!canManageRoleByHierarchy(server, me.id, actorMember, p[3])) {
          return err('MissingPermission', 403)
        }
        const rolePermissions = { ...(c.role_permissions ?? {}) }
        rolePermissions[p[3]] = { a: allow, d: deny }
        const { error: updateError } = await db.from('st_channels')
          .update({ role_permissions: rolePermissions }).eq('id', p[1])
        if (updateError) {
          console.error('Channel role permission update failed', updateError)
          return err('InternalError', 500)
        }
      }

      const { data, error: fetchError } = await db.from('st_channels')
        .select('*').eq('id', p[1]).single()
      if (fetchError || !data) return err('InternalError', 500)
      await publishChannelUpdate(data)
      return json(channelObject(data))
    }
    if (p[0] === 'channels' && p[2] === 'messages' && p.length === 3) {
      if (req.method === 'POST') {
        const access = await getChannelAccess(me.id, p[1])
        if (!access || (access.permissions & (1n << 20n)) === 0n) return err('NotFound', 404)
        const c = access.channel
        if (c.channel_type === 'ForumChannel') return err('ForumPostRequired', 400)
        if (c.parent_id && c.locked) return err('ThreadLocked', 403)
        if (c.parent_id && c.archived) {
          await db.from('st_channels').update({ archived: false, archived_at: null }).eq('id', c.id)
        }
        if ((access.permissions & (1n << 22n)) === 0n) return err('MissingPermission', 403)
        const b = await bodyJson(req), content = String(b.content ?? '').trim()
        if (content.length > 2000) return err('MessageTooLong')
        const hasMassMention = /(?:^|\s)@(everyone|online)\b|<@(EVERYONE|ONLINE)>/i.test(content)
        const hasRoleMention = /<%[0-9A-HJKMNP-TV-Z]{26}>|<@&[A-Z0-9]{26}>/.test(content)
        if (c.server_id && hasMassMention && (access.permissions & (1n << 37n)) === 0n) {
          return err('MissingPermission', 403)
        }
        if (c.server_id && hasRoleMention && (access.permissions & (1n << 38n)) === 0n) {
          return err('MissingPermission', 403)
        }
        const parsedEmbeds = sanitizeEmbedPayloads(b.embeds)
        if (parsedEmbeds.error) return err(parsedEmbeds.error)
        const embeds = parsedEmbeds.embeds ?? []
        if (!content && embeds.length === 0 && !(Array.isArray(b.attachments) && b.attachments.length)) return err('EmptyMessage')
        if (embeds.length && (access.permissions & (1n << 26n)) === 0n) return err('MissingPermission', 403)
        const nonce = String(b.nonce ?? '')
        if (nonce.length > 128) return err('InvalidNonce', 400)
        if (b.attachments != null && !Array.isArray(b.attachments)) return err('InvalidAttachments', 400)
        const requestedAttachments = Array.isArray(b.attachments) ? b.attachments as unknown[] : []
        if (requestedAttachments.some((id) =>
          typeof id !== 'string' || !/^[0-9A-HJKMNP-TV-Z]{26}$/.test(id)
        )) return err('InvalidAttachments', 400)
        const attachmentIds = [...new Set(requestedAttachments as string[])]
        if (attachmentIds.length > 10) return err('TooManyAttachments', 400)
        if (attachmentIds.length) {
          if ((access.permissions & (1n << 27n)) === 0n) return err('MissingPermission', 403)
          const { data: ownedFiles, error: ownershipError } = await db.from('st_files')
            .select('id')
            .in('id', attachmentIds)
            .eq('tag', 'attachments')
            .eq('owner_id', me.id)
          if (ownershipError) {
            console.error('Message attachment ownership check failed', ownershipError)
            return err('InternalError', 500)
          }
          const ownedIds = new Set((ownedFiles ?? []).map((file: any) => String(file.id)))
          if (attachmentIds.some((id) => !ownedIds.has(id))) return err('InvalidAttachments', 400)
        }
        const att = attachmentIds.map((id: string) => ({ _id: id, tag: 'attachments' }))
        const row = {
          id: ulid(), channel_id: p[1], author_id: me.id, content: content || null, nonce: nonce || null,
          replies: (b.replies ?? []).map((r: any) => r.id), attachments: att, embeds,
          mentions: [...new Set([...(content.match(/<@([A-Z0-9]{26})>/g) ?? []).map((x: string) => x.slice(2, -1))])],
        }
        const { data, error } = await db.from('st_messages').insert(row).select('*').single()
        if (error) {
          // The partial unique index makes client retries idempotent without a
          // preflight SELECT on every successful message send.
          if (nonce && error.code === '23505') {
            const { data: duplicate, error: duplicateError } = await db.from('st_messages')
              .select('*').eq('channel_id', p[1]).eq('author_id', me.id).eq('nonce', nonce).maybeSingle()
            if (!duplicateError && duplicate) {
              const [hydratedDuplicate] = await hydrateMessagePolls([duplicate], me.id)
              return json(hydratedDuplicate ?? messageObject(duplicate))
            }
          }
          console.error('Message insert failed', error)
          return err('InternalError', 500)
        }
        queueMessagePush(c, data)
        // Persist the channel pointer and hydrate the response concurrently;
        // neither operation depends on the result of the other.
        const [channelUpdate, hydratedRows] = await Promise.all([
          db.from('st_channels').update({ last_message_id: row.id }).eq('id', p[1]),
          hydrateMessagePolls([data], me.id),
        ])
        if (channelUpdate.error) console.error('Channel last-message update failed', channelUpdate.error)
        const [hydratedMessage] = hydratedRows
        await publishMessageRealtime('Message', c, data)
        return json(hydratedMessage ?? messageObject(data))
      }
      if (req.method === 'GET') {
        const c = await canReadChannel(me.id, p[1])
        if (!c) return err('NotFound', 404)
        const limit = Math.max(1, Math.min(Number(url.searchParams.get('limit')) || 50, 100))
        const before = url.searchParams.get('before'), after = url.searchParams.get('after'), nearby = url.searchParams.get('nearby')
        let q = db.from('st_messages').select('*').eq('channel_id', p[1]).order('id', { ascending: false }).limit(limit)
        if (before) q = q.lt('id', before)
        if (after) q = q.gt('id', after)
        if (nearby) q = q.gte('id', nearby)
        const { data } = await q
        const rows = data ?? []
        if (url.searchParams.get('include_users') !== 'true') {
          const messages = await hydrateMessagePolls(rows, me.id)
          return json(messages)
        }

        // Hydrate message polls, authors/relationships, and server memberships
        // concurrently. These are independent reads; serial PostgREST round-trips
        // made opening a channel slower than the underlying indexed SQL queries.
        const userIds = [...new Set(rows.map((m: any) => m.author_id))]
        const usersPromise = (async () => {
          if (!userIds.length) return []
          const { data: users } = await db.from('st_users').select('*').in('id', userIds)
          return userObjects(users ?? [], me.id)
        })()
        const membersPromise = (async () => {
          if (!c.server_id || !userIds.length) return []
          const { data: mem } = await db.from('st_members')
            .select('*').eq('server_id', c.server_id).in('user_id', userIds)
          return mem ?? []
        })()
        const [messages, users, members] = await Promise.all([
          hydrateMessagePolls(rows, me.id),
          usersPromise,
          membersPromise,
        ])
        return json({ messages, users, members: members.map(memberObject) })
      }
    }
    if (p[0] === 'channels' && p[2] === 'messages' && p.length === 4) {
      const access = await getChannelAccess(me.id, p[1])
      if (!access || (access.permissions & (1n << 20n)) === 0n) return err('NotFound', 404)
      const c = access.channel
      const messageId = p[3]
      if (req.method === 'GET') {
        const { data } = await db.from('st_messages').select('*').eq('id', messageId).eq('channel_id', p[1]).maybeSingle()
        if (!data) return err('NotFound', 404)
        const hydrated = await hydrateMessagePolls([data], me.id)
        return json(hydrated[0] ?? messageObject(data))
      }
      if (req.method === 'PATCH') {
        const b = await bodyJson(req)
        const { data: old } = await db.from('st_messages').select('*').eq('id', messageId).eq('channel_id', p[1]).maybeSingle()
        if (!old || (old.author_id !== me.id && (access.permissions & (1n << 23n)) === 0n)) return err('NotFound', 404)
        if (c.parent_id && c.locked) return err('ThreadLocked', 403)
        const update: any = {
          content: b.content ?? old.content ?? '',
          edited_at: new Date().toISOString(),
        }
        if ('attachments' in b) {
          if (!Array.isArray(b.attachments)) return err('InvalidAttachments', 400)
          if (b.attachments.length > 10 || b.attachments.some((id: unknown) =>
            typeof id !== 'string' || id.length === 0 || id.length > 128
          )) return err('TooManyAttachments', 400)

          const oldAttachments = Array.isArray(old.attachments) ? old.attachments : []
          const oldAttachmentIds = new Set(oldAttachments.map((attachment: any) =>
            String(attachment?._id ?? attachment?.id ?? '')
          ).filter(Boolean))
          const requestedIds = [...new Set(b.attachments as string[])]
          const addedIds = requestedIds.filter((id) => !oldAttachmentIds.has(id))

          if (addedIds.length) {
            const access = await getChannelAccess(me.id, p[1])
            if (!access || (access.permissions & (1n << 27n)) === 0n) {
              return err('MissingPermission', 403)
            }
            const { data: ownedFiles, error: ownershipError } = await db.from('st_files')
              .select('id')
              .in('id', addedIds)
              .eq('tag', 'attachments')
              .eq('owner_id', me.id)
            if (ownershipError) {
              console.error('Forum edited attachment ownership check failed', ownershipError)
              return err('InternalError', 500)
            }
            const ownedIds = new Set((ownedFiles ?? []).map((file: any) => String(file.id)))
            if (addedIds.some((id) => !ownedIds.has(id))) return err('InvalidAttachments', 400)
          }

          const newAttachments = requestedIds.map((id) => ({ _id: id, tag: 'attachments' }))
          const uniqueAttachments = new Map<string, any>()
          // New media is placed first so a newly added forum thumbnail becomes
          // the first image shown on the post card, while older files are kept.
          for (const attachment of [...newAttachments, ...oldAttachments]) {
            const id = String(attachment?._id ?? attachment?.id ?? '')
            if (id) uniqueAttachments.set(id, attachment)
          }
          if (uniqueAttachments.size > 10) return err('TooManyAttachments', 400)
          update.attachments = [...uniqueAttachments.values()]
        }
        const { data, error } = await db.from('st_messages').update(update).eq('id', messageId).select('*').single()
        if (error) return err('InternalError', 500)
        await publishMessageRealtime('MessageUpdate', c, data)
        const [hydratedMessage] = await hydrateMessagePolls([data], me.id)
        return json(hydratedMessage ?? messageObject(data))
      }
      if (req.method === 'DELETE') {
        const { data: old } = await db.from('st_messages').select('author_id').eq('id', messageId).eq('channel_id', p[1]).maybeSingle()
        if (!old || (old.author_id !== me.id && (access.permissions & (1n << 23n)) === 0n)) return err('NotFound', 404)
        const { error: deleteError } = await db.from('st_messages').delete().eq('id', messageId)
        if (deleteError) return err('InternalError', 500)
        await publishMessageRealtime('MessageDelete', c, { id: messageId, channel: p[1] })
        return empty()
      }
    }
    // Polls: creation and all vote mutations are guarded by the authenticated
    // Duper session and channel permissions. The SQL functions keep writes atomic.
    if (req.method === 'POST' && p[0] === 'channels' && p[2] === 'polls' && p.length === 3) {
      const access = await getChannelAccess(me.id, p[1])
      if (!access ||
          (access.permissions & (1n << 20n)) === 0n ||
          (access.permissions & (1n << 22n)) === 0n) return err('MissingPermission', 403)
      const channel = access.channel
      const b = await bodyJson(req)
      const question = String(b.question ?? '').trim()
      const optionsInput = Array.isArray(b.options) ? b.options : []
      if (!question || question.length > 300 || optionsInput.length < 2 || optionsInput.length > 10) {
        return err('InvalidPoll', 400)
      }
      const options = optionsInput.map((value: any, index: number) => ({
        id: ulid(),
        label: String(typeof value === 'string' ? value : value?.text ?? '').trim(),
        position: index,
      }))
      if (options.some((option: any) => !option.label || option.label.length > 55)) return err('InvalidPollOption', 400)
      const durationHours = Number(b.duration_hours ?? 24)
      if (![1, 4, 8, 24, 72, 168].includes(durationHours)) return err('InvalidPollDuration', 400)

      const pollId = ulid()
      const messageId = ulid()
      const nonce = String(b.nonce ?? ulid())
      const expiresAt = new Date(Date.now() + durationHours * 60 * 60 * 1000).toISOString()
      const pollPreview = {
        id: pollId, question, allow_multiselect: b.allow_multiselect === true,
        expires_at: expiresAt, closed_at: null, total_votes: 0, my_votes: [],
        options: options.map((option: any) => ({ id: option.id, text: option.label, position: option.position, votes: 0, me_voted: false })),
      }

      const { data: message, error } = await db.rpc('st_create_poll_message', {
        p_message_id: messageId,
        p_poll_id: pollId,
        p_channel_id: p[1],
        p_user_id: me.id,
        p_nonce: nonce,
        p_question: question,
        p_allow_multiselect: b.allow_multiselect === true,
        p_expires_at: expiresAt,
        p_options: options,
        p_poll_embed: { type: 'poll', poll: pollPreview },
      })
      if (error || !message) {
        console.error('Poll creation failed', error)
        return err('PollCreateFailed', 500)
      }
      queueMessagePush(channel, message)
      return json((await hydrateMessagePolls([message], me.id))[0] ?? messageObject(message))
    }

    if (p[0] === 'channels' && p[2] === 'polls' && p.length === 4) {
      const channel = await canReadChannel(me.id, p[1])
      if (!channel) return err('NotFound', 404)
      const { data: poll } = await db.from('st_polls').select('id')
        .eq('id', p[3]).eq('channel_id', p[1]).maybeSingle()
      if (!poll) return err('NotFound', 404)
      if (req.method === 'GET') {
        const view = await pollView(p[3], me.id)
        return view ? json(view) : err('NotFound', 404)
      }
    }

    if (p[0] === 'channels' && p[2] === 'polls' && p[4] === 'votes' && p.length === 5) {
      const channel = await canReadChannel(me.id, p[1])
      if (!channel) return err('NotFound', 404)
      const { data: poll } = await db.from('st_polls').select('id')
        .eq('id', p[3]).eq('channel_id', p[1]).maybeSingle()
      if (!poll) return err('NotFound', 404)
      if (req.method === 'PUT') {
        const b = await bodyJson(req)
        const optionId = String(b.option_id ?? '')
        if (!optionId) return err('InvalidPollOption', 400)
        const { error } = await db.rpc('st_cast_poll_vote', {
          p_poll_id: p[3], p_option_id: optionId, p_user_id: me.id,
        })
        if (error) {
          const reason = String(error.message ?? '')
          if (reason.includes('POLL_CLOSED')) return err('PollClosed', 409)
          if (reason.includes('POLL_OPTION_NOT_FOUND')) return err('InvalidPollOption', 400)
          console.error('Poll vote failed', error)
          return err('PollVoteFailed', 500)
        }
        const view = await publishPollUpdate(p[1], p[3], me.id)
        return view ? json(view) : err('NotFound', 404)
      }
    }

    if (p[0] === 'channels' && p[2] === 'polls' && p[4] === 'votes' && p.length === 6 && req.method === 'DELETE') {
      const channel = await canReadChannel(me.id, p[1])
      if (!channel) return err('NotFound', 404)
      const { data: poll } = await db.from('st_polls').select('id')
        .eq('id', p[3]).eq('channel_id', p[1]).maybeSingle()
      if (!poll) return err('NotFound', 404)
      const optionId = p[5]
      const { error } = await db.rpc('st_remove_poll_vote', {
        p_poll_id: p[3], p_option_id: optionId, p_user_id: me.id,
      })
      if (error) {
        if (String(error.message ?? '').includes('POLL_CLOSED')) return err('PollClosed', 409)
        console.error('Poll vote removal failed', error)
        return err('PollVoteFailed', 500)
      }
      const view = await publishPollUpdate(p[1], p[3], me.id)
      return view ? json(view) : err('NotFound', 404)
    }

    if (p[0] === 'channels' && p[2] === 'polls' && p[4] === 'end' && p.length === 5 && req.method === 'POST') {
      const channel = await canReadChannel(me.id, p[1])
      if (!channel) return err('NotFound', 404)
      const { data: poll } = await db.from('st_polls').select('id,created_by')
        .eq('id', p[3]).eq('channel_id', p[1]).maybeSingle()
      if (!poll) return err('NotFound', 404)
      const allowed = poll.created_by === me.id ||
        (channel.server_id && await canManageServer(me.id, channel.server_id, 1n << 23n))
      if (!allowed) return err('MissingPermission', 403)
      const { error } = await db.rpc('st_end_poll', { p_poll_id: p[3] })
      if (error) {
        if (String(error.message ?? '').includes('POLL_NOT_FOUND')) return err('NotFound', 404)
        console.error('Poll end failed', error)
        return err('PollEndFailed', 500)
      }
      const view = await publishPollUpdate(p[1], p[3], me.id)
      return view ? json(view) : err('NotFound', 404)
    }

    if (req.method === 'PUT' && p[0] === 'channels' && p[2] === 'ack' && p[3]) {
      if (!await canReadChannel(me.id, p[1])) return err('NotFound', 404)
      await db.from('st_unreads').upsert({ channel_id: p[1], user_id: me.id, last_id: p[3], updated_at: new Date().toISOString() }, { onConflict: 'channel_id,user_id' })
      return empty()
    }
    if (p[0] === 'channels' && p[2] === 'messages' && p[4] === 'reactions' && p[5]) {
      const access = await getChannelAccess(me.id, p[1])
      if (!access || (access.permissions & (1n << 20n)) === 0n) return err('NotFound', 404)
      if ((access.permissions & (1n << 29n)) === 0n) return err('MissingPermission', 403)
      const c = access.channel
      const emoji = decodeURIComponent(p[5]), mid = p[3]
      const { data: message, error: messageError } = await db.from('st_messages')
        .select('id,channel_id').eq('id', mid).eq('channel_id', p[1]).maybeSingle()
      if (messageError) return err('InternalError', 500)
      if (!message) return err('NotFound', 404)

      const { data: existingReaction, error: existingError } = await db.from('st_reactions')
        .select('user_id').eq('message_id', mid).eq('user_id', me.id).eq('emoji', emoji).maybeSingle()
      if (existingError) return err('InternalError', 500)
      let eventType: string | null = null
      if (req.method === 'PUT') {
        if (!existingReaction) {
          const { error } = await db.from('st_reactions')
            .upsert({ message_id: mid, user_id: me.id, emoji }, { onConflict: 'message_id,user_id,emoji' })
          if (error) return err('InternalError', 500)
          eventType = 'MessageReact'
        }
      } else if (req.method === 'DELETE') {
        if (existingReaction) {
          const { error } = await db.from('st_reactions')
            .delete().eq('message_id', mid).eq('user_id', me.id).eq('emoji', emoji)
          if (error) return err('InternalError', 500)
          eventType = 'MessageUnreact'
        }
      } else return err('NotFound', 404)

      const { data: all, error: allError } = await db.from('st_reactions')
        .select('emoji,user_id').eq('message_id', mid)
      if (allError) return err('InternalError', 500)
      const grouped: any = {}
      for (const reaction of all ?? []) {
        grouped[(reaction as any).emoji] ??= []
        grouped[(reaction as any).emoji].push((reaction as any).user_id)
      }
      const { error: messageUpdateError } = await db.from('st_messages')
        .update({ reactions: grouped }).eq('id', mid).eq('channel_id', p[1])
      if (messageUpdateError) return err('InternalError', 500)
      if (eventType) {
        const { error: eventError } = await db.from('st_events').insert({
          event_type: eventType,
          server_id: c.server_id ?? null,
          channel_id: p[1],
          payload: {
            id: mid,
            channel_id: p[1],
            user_id: me.id,
            emoji_id: emoji,
          },
        })
        if (eventError) console.error('Message reaction realtime event insert failed', eventType, mid, eventError)
      }
      return empty()
    }
    if (p[0] === 'channels' && p[2] === 'messages' && p[4] === 'pin') {
      const access = await getChannelAccess(me.id, p[1])
      if (!access || (access.permissions & (1n << 20n)) === 0n) return err('NotFound', 404)
      const c = access.channel
      if (c.server_id && (access.permissions & (1n << 23n)) === 0n) return err('MissingPermission', 403)
      const { data: message, error: messageError } = await db.from('st_messages')
        .select('id').eq('id', p[3]).eq('channel_id', p[1]).maybeSingle()
      if (messageError) return err('InternalError', 500)
      if (!message) return err('NotFound', 404)
      if (req.method === 'POST') {
        const { error: pinError } = await db.from('st_pins').upsert(
          { channel_id: p[1], message_id: p[3], pinned_by: me.id },
          { onConflict: 'channel_id,message_id' },
        )
        if (pinError) return err('InternalError', 500)
        const { data, error } = await db.from('st_messages').update({ pinned: true })
          .eq('id', p[3]).eq('channel_id', p[1]).select('*').single()
        if (error) return err('InternalError', 500)
        await publishMessageRealtime('MessageUpdate', c, data)
        return empty()
      }
      if (req.method === 'DELETE') {
        const { error: pinDeleteError } = await db.from('st_pins').delete()
          .eq('channel_id', p[1]).eq('message_id', p[3])
        if (pinDeleteError) return err('InternalError', 500)
        const { data, error } = await db.from('st_messages').update({ pinned: false })
          .eq('id', p[3]).eq('channel_id', p[1]).select('*').single()
        if (error) return err('InternalError', 500)
        await publishMessageRealtime('MessageUpdate', c, data)
        return empty()
      }
    }
    if (req.method === 'POST' && p[0] === 'channels' && p[2] === 'invites') {
      const c = await canReadChannel(me.id, p[1])
      if (!c || !c.server_id) return err('NotFound', 404)
      if (!await canManageServer(me.id, c.server_id, 1n << 25n)) return err('MissingPermission', 403)
      return json(await makeInvite(c.server_id, c.id, me.id))
    }
    if (req.method === 'DELETE' && p[0] === 'channels' && p.length === 2) {
      const c = await canReadChannel(me.id, p[1])
      if (!c) return err('NotFound', 404)
      if (c.server_id) {
        if (c.owner_id !== me.id && !await canManageServer(me.id, c.server_id, 1n << 0n)) return err('MissingPermission', 403)
        const { error: deleteError } = await db.from('st_channels').delete().eq('id', p[1])
        if (deleteError) return err('InternalError', 500)
        const { error: channelEventError } = await db.from('st_events').insert({
          event_type: 'ChannelDelete',
          server_id: c.server_id,
          payload: { id: c.id },
        })
        if (channelEventError) console.error('Server channel delete event failed', channelEventError)
      } else {
        const { error } = await db.from('st_channel_recipients')
          .delete().eq('channel_id', p[1]).eq('user_id', me.id)
        if (error) return err('InternalError', 500)

        if (c.channel_type === 'Group') {
          const remaining = await recipients(p[1])
          if (remaining.length === 0) {
            const { error: inactiveError } = await db.from('st_channels')
              .update({ active: false }).eq('id', p[1])
            if (inactiveError) return err('InternalError', 500)
            await publishChannelDeleteToUser(p[1], me.id)
          } else {
            const ownerId = c.owner_id === me.id ? remaining[0] : c.owner_id
            const { data: updatedChannel, error: channelError } = await db.from('st_channels')
              .update({ owner_id: ownerId, active: true }).eq('id', p[1]).select('*').single()
            if (channelError || !updatedChannel) return err('InternalError', 500)
            await publishChannelDeleteToUser(p[1], me.id)
            await publishChannelUpdate({ ...updatedChannel, recipients: remaining })
          }
        } else {
          await db.from('st_channels').update({ active: false }).eq('id', p[1])
        }
      }
      return empty()
    }
    if (req.method === 'POST' && p[0] === 'channels' && p[2] === 'search') {
      if (!await canReadChannel(me.id, p[1])) return err('NotFound', 404)
      const b = await bodyJson(req), limit = Math.max(1, Math.min(Number(b.limit) || 50, 100))
      let q = db.from('st_messages').select('*').eq('channel_id', p[1]).order('id', { ascending: b.sort === 'Oldest' }).limit(limit)
      if (b.query) q = q.ilike('content', '%' + String(b.query).slice(0, 64) + '%')
      if (b.pinned === true) q = q.eq('pinned', true)
      if (b.before) q = q.lt('id', b.before)
      if (b.after) q = q.gt('id', b.after)
      const { data } = await q, rows = data ?? [], messages = rows.map(messageObject)
      if (b.include_users !== true) return json(messages)
      const ids = [...new Set(rows.map((m: any) => m.author_id))]
      const { data: users } = ids.length ? await db.from('st_users').select('*').in('id', ids) : { data: [] }
      return json({ messages, users: await userObjects(users ?? [], me.id), members: [] })
    }

    // Invite management and joining.
    if (req.method === 'GET' && p[0] === 'servers' && p[2] === 'invites') {
      if (!await membership(me.id, p[1])) return err('NotFound', 404)
      if (!await canManageServer(me.id, p[1], 1n << 25n)) return err('MissingPermission', 403)
      const { data } = await db.from('st_invites').select('*').eq('server_id', p[1]).order('created_at', { ascending: false })
      return json((data ?? []).map((x: any) => ({ type: 'Server', _id: x.code, server: x.server_id, creator: x.creator_id, channel: x.channel_id })))
    }
    if (req.method === 'DELETE' && p[0] === 'invites' && p[1]) {
      const { data: inv } = await db.from('st_invites').select('*').eq('code', p[1]).maybeSingle()
      if (!inv || !await canManageServer(me.id, inv.server_id, 1n << 25n)) return err('MissingPermission', 403)
      await db.from('st_invites').delete().eq('code', p[1])
      return empty()
    }
    if (req.method === 'POST' && p[0] === 'invites' && p[1]) {
      const invite = await getInvite(p[1])
      if (!invite) return err('UnknownInvite', 404)
      const serverId = invite.server_id
      const { data: banned } = await db.from('st_bans').select('user_id').eq('server_id', serverId).eq('user_id', me.id).maybeSingle()
      if (banned) return err('Banned', 403)
      const { data: existingMember, error: existingMemberError } = await db.from('st_members')
        .select('user_id').eq('server_id', serverId).eq('user_id', me.id).maybeSingle()
      if (existingMemberError) return err('InternalError', 500)
      let justJoined = false
      if (!existingMember) {
        const { data: insertedMember, error: insertMemberError } = await db.from('st_members')
          .upsert({ server_id: serverId, user_id: me.id }, { onConflict: 'server_id,user_id', ignoreDuplicates: true })
          .select('user_id').maybeSingle()
        if (insertMemberError) return err('InternalError', 500)
        justJoined = !!insertedMember
      }
      if (justJoined) {
        scheduleMemberLifecycleEvents('ServerMemberJoin', serverId, me.id, me.id, 'user_joined')
        const { data: inviteUse } = await db.from('st_invites').select('uses').eq('code', p[1]).single()
        if (inviteUse) await db.from('st_invites').update({ uses: Number(inviteUse.uses ?? 0) + 1 }).eq('code', p[1])
      }
      const [{ data: s }, { data: cs }, { data: joinedMember }] = await Promise.all([
        db.from('st_servers').select('*').eq('id', serverId).single(),
        db.from('st_channels').select('*').eq('server_id', serverId),
        db.from('st_members').select('roles,timeout_until').eq('server_id', serverId).eq('user_id', me.id).maybeSingle(),
      ])
      if (!s) return err('NotFound', 404)
      const visibleChannels = filterChannelsVisibleToMember(me.id, s, joinedMember, cs ?? [])
      return json({
        type: 'Server',
        channels: visibleChannels.map((channel: any) => channelObject(channel, [])),
        server: serverObject(s, visibleChannels),
      })
    }

    // File storage: private bucket; every request is authenticated.
    if (req.method === 'POST' && ['attachments', 'avatars', 'icons', 'banners', 'backgrounds', 'emojis'].includes(p[0])) {
      const form = await req.formData(), file = form.get('file')
      if (!(file instanceof File)) return err('MissingFile')
      const tag = p[0], max = tag === 'attachments' ? 52428800 : tag === 'banners' || tag === 'backgrounds' ? 16777216 : 8388608
      if (file.size <= 0 || file.size > max) return err('FileTooLarge', 413)
      const id = ulid(), objectPath = tag + '/' + me.id + '/' + id, bytes = new Uint8Array(await file.arrayBuffer())
      const { error } = await db.storage.from(BUCKET).upload(objectPath, bytes, { contentType: file.type || 'application/octet-stream', upsert: false })
      if (error) return err('UploadFailed', 500)
      const { error: metaError } = await db.from('st_files').insert({
        id, tag, owner_id: me.id, filename: file.name || id, object_path: objectPath,
        content_type: file.type || 'application/octet-stream', size: file.size,
      })
      if (metaError) { await db.storage.from(BUCKET).remove([objectPath]); return err('UploadFailed', 500) }
      return json({ id })
    }
    if (req.method === 'GET' && ['attachments', 'avatars', 'icons', 'banners', 'backgrounds', 'emojis'].includes(p[0]) && p[1]) {
      const { data: f } = await db.from('st_files').select('*').eq('id', p[1]).eq('tag', p[0]).maybeSingle()
      if (!f) return err('NotFound', 404)
      if (p[0] === 'emojis') {
        const { data: emoji, error: emojiError } = await db.from('st_emojis')
          .select('server_id')
          .eq('file_id', f.id)
          .maybeSingle()
        if (emojiError || !emoji?.server_id ||
            !await canAccessServerMedia(me.id, String(emoji.server_id))) {
          return err('NotFound', 404)
        }
      }
      if (p[0] === 'attachments') {
        const { data: refs, error: refsError } = await db.from('st_messages')
          .select('channel_id')
          .contains('attachments', JSON.stringify([{ _id: f.id }]))
        if (refsError) {
          console.error('Attachment message-reference lookup failed', {
            fileId: f.id,
            message: refsError.message,
          })
          return err('InternalError', 500)
        }

        let allowed = f.owner_id === me.id
        if (!allowed) {
          for (const reference of refs ?? []) {
            const channel = await canReadChannel(me.id, String((reference as any).channel_id ?? ''))
            if (channel) {
              allowed = true
              break
            }
          }
        }
        if (!allowed) {
          // Do not log the session token or file bytes. IDs are sufficient to
          // diagnose stale metadata and membership mismatches in Edge logs.
          console.warn('Attachment access denied', {
            fileId: f.id,
            viewerId: me.id,
            referencedChannels: (refs ?? []).map((reference: any) => reference.channel_id),
          })
          return err('NotFound', 404)
        }
      }
      const isTransformableImage = /^image\/(jpeg|png|webp|avif)$/i.test(String(f.content_type ?? ''))
      const width = Number(url.searchParams.get('width'))
      const height = Number(url.searchParams.get('height'))
      const qualityParam = Number(url.searchParams.get('quality'))
      const resizeParam = url.searchParams.get('resize')
      const transform = IMAGE_TRANSFORMS_ENABLED && isTransformableImage &&
        Number.isInteger(width) && width >= 1 && width <= 1280 &&
        Number.isInteger(height) && height >= 1 && height <= 1280
        ? {
            width,
            height,
            quality: Number.isInteger(qualityParam) ? Math.max(50, Math.min(85, qualityParam)) : 78,
            resize: resizeParam === 'cover' ? 'cover' as const : 'contain' as const,
          }
        : null

      let downloadResult = transform
        ? await db.storage.from(BUCKET).download(f.object_path, { transform })
        : await db.storage.from(BUCKET).download(f.object_path)

      // A disabled/unsupported transform must never make an otherwise valid
      // avatar or attachment disappear; fall back to the original object.
      if (downloadResult.error && transform) {
        downloadResult = await db.storage.from(BUCKET).download(f.object_path)
      }
      const blob = downloadResult.data
      if (downloadResult.error || !blob) return err('NotFound', 404)

      const isPublicMedia = ['avatars', 'icons', 'banners', 'backgrounds'].includes(p[0])
      return new Response(blob.stream(), {
        headers: {
          'content-type': blob.type || f.content_type,
          'content-length': String(blob.size),
          'cache-control': isPublicMedia
            ? 'public,max-age=31536000,immutable'
            : 'private,max-age=3600',
          'access-control-allow-origin': '*',
        },
      })
    }

    // User reports and custom emojis.
    if (req.method === 'POST' && route === 'POST /safety/report') {
      const b = await bodyJson(req), report = b.content ?? {}
      if (!report.id || !report.type || !report.report_reason) return err('InvalidFormData')
      const { error } = await db.from('st_reports').insert({
        id: ulid(), reporter_id: me.id, report_type: report.type,
        target_id: report.id, report_reason: report.report_reason,
        additional_context: b.additional_context ?? null,
      })
      return error ? err('InternalError', 500) : empty()
    }
    if (p[0] === 'custom' && p[1] === 'emoji' && p[2]) {
      if (req.method === 'GET') {
        const { data: e, error } = await db.from('st_emojis').select('*').eq('id', p[2]).maybeSingle()
        if (error || !e || !e.server_id ||
            !await canAccessServerMedia(me.id, String(e.server_id))) return err('NotFound', 404)
        return json({ _id: e.id, creator_id: e.creator_id, parent: { type: 'Server', id: e.server_id }, name: e.name, animated: e.animated, nsfw: e.nsfw })
      }
      if (req.method === 'PUT') {
        const b = await bodyJson(req), fileId = p[2]
        const { data: file, error: fileError } = await db.from('st_files').select('*').eq('id', fileId).maybeSingle()
        const serverId = typeof b.parent?.id === 'string' ? b.parent.id : ''
        const supportedImage = typeof file?.content_type === 'string' &&
          /^image\/(png|jpe?g|gif|webp|avif)$/i.test(file.content_type)
        if (fileError || !file || file.tag !== 'emojis' || file.owner_id !== me.id ||
            !supportedImage || !serverId ||
            !await canManageServer(me.id, serverId, 1n << 4n)) return err('MissingPermission', 403)
        const row = { id: fileId, creator_id: me.id, server_id: serverId, name: String(b.name ?? 'emoji').slice(0, 32), animated: file.content_type === 'image/gif', nsfw: false, file_id: fileId }
        const { error } = await db.from('st_emojis').upsert(row)
        if (error) return err('InternalError', 500)
        const emojiObject = {
          type: 'EmojiCreate',
          _id: fileId,
          creator_id: me.id,
          parent: { type: 'Server', id: serverId },
          name: row.name,
          animated: row.animated,
          nsfw: false,
        }
        const { error: emojiEventError } = await db.from('st_events').insert({
          event_type: 'EmojiCreate',
          server_id: serverId,
          payload: emojiObject,
        })
        if (emojiEventError) console.error('Emoji create realtime event insert failed', serverId, fileId, emojiEventError)
        return json({
          _id: fileId,
          creator_id: me.id,
          parent: { type: 'Server', id: serverId },
          name: row.name,
          animated: row.animated,
          nsfw: false,
        })
      }
      if (req.method === 'DELETE') {
        const { data: e } = await db.from('st_emojis').select('*').eq('id', p[2]).maybeSingle()
        if (!e || !await canManageServer(me.id, e.server_id, 1n << 4n)) return err('MissingPermission', 403)
        const { error: emojiDeleteError } = await db.from('st_emojis').delete().eq('id', p[2])
        if (emojiDeleteError) return err('InternalError', 500)
        const { error: emojiEventError } = await db.from('st_events').insert({
          event_type: 'EmojiDelete',
          server_id: e.server_id,
          payload: { id: e.id },
        })
        if (emojiEventError) console.error('Emoji delete realtime event insert failed', e.server_id, e.id, emojiEventError)
        return empty()
      }
    }

    // Store FCM registrations and report database errors to the client.
    // Actual outbound delivery still requires an FCM service credential.
    if (route === 'POST /push/subscribe') {
      const b = await bodyJson(req)
      const { error } = await db.from('st_push_subscriptions').upsert({
        user_id: me.id, endpoint: String(b.endpoint ?? 'fcm'),
        auth_secret: b.auth ?? null, p256dh: b.p256dh ?? null, updated_at: new Date().toISOString(),
      }, { onConflict: 'user_id,endpoint' })
      if (error) {
        console.error('FCM subscription registration failed', error)
        return err('InternalError', 500)
      }
      return empty()
    }
    if (route === 'POST /push/unsubscribe') {
      const { error } = await db.from('st_push_subscriptions').delete().eq('user_id', me.id)
      if (error) {
        console.error('FCM subscription removal failed', error)
        return err('InternalError', 500)
      }
      return empty()
    }

    return err('NotFound', 404)
  } catch (e) {
    console.error('Duper API error', e)
    return err('InternalError', 500)
  }
})