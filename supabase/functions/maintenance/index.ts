import { createClient } from 'npm:@supabase/supabase-js@2.45.4'

const url = Deno.env.get('SUPABASE_URL')!
const serviceRoleKey = Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!
const supabase = createClient(url, serviceRoleKey, {
  auth: { persistSession: false, autoRefreshToken: false },
})
const bucket = 'duper-files'
const retentionMs = 14 * 24 * 60 * 60 * 1000

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json', 'cache-control': 'no-store' },
  })

Deno.serve(async (req) => {
  if (req.method !== 'POST') return json({ error: 'MethodNotAllowed' }, 405)

  try {
    const suppliedToken = req.headers.get('x-maintenance-secret') ?? ''
    if (suppliedToken.length < 32) return json({ error: 'Unauthorized' }, 401)

    const { data: valid, error: verifyError } = await supabase.rpc(
      'verify_duper_maintenance_secret',
      { p_token: suppliedToken },
    )
    if (verifyError || valid !== true) return json({ error: 'Unauthorized' }, 401)

    const { data: claimed, error: claimError } = await supabase.rpc('claim_duper_maintenance')
    if (claimError) throw claimError
    if (claimed !== true) {
      return json({ status: 'skipped', reason: 'not_due_or_already_running' })
    }

    const cutoff = new Date(Date.now() - retentionMs).toISOString()
    let deletedMessages = 0
    let deletedFiles = 0
    let deletedMediaFiles = 0
    let deletedEvents = 0

    try {
      // The database performs the deletion atomically and re-checks retention
      // rules in the same transaction. DMs and group conversations are never eligible.
      for (;;) {
        const { data: batchDeleted, error: pruneError } = await supabase.rpc(
          'duper_prune_old_server_messages',
          {
            p_before: cutoff,
            p_keep_recent: 100,
            p_batch_size: 500,
          },
        )

        if (pruneError) throw pruneError
        const batchCount = Number(batchDeleted ?? 0)
        if (!Number.isSafeInteger(batchCount) || batchCount < 0) {
          throw new Error('The message-retention routine returned an invalid row count.')
        }

        deletedMessages += batchCount
        if (batchCount < 500) break
      }

      // Delete only old attachment objects that are unreferenced by every
      // remaining message. Profile images, icons, banners and backgrounds stay.
      // Always request the first page: each processed batch is deleted, so offset paging
      // would skip records as the remaining result set shrinks.
      for (;;) {
        const { data: files, error: filesError } = await supabase.rpc(
          'get_duper_orphaned_attachment_files',
          { p_before: cutoff },
        ).range(0, 499)

        if (filesError) throw filesError
        if (!files?.length) break

        for (let start = 0; start < files.length; start += 100) {
          const batch = files.slice(start, start + 100)
          const ids = batch.map((file: { id: string }) => file.id)
          const paths = batch.map((file: { object_path: string }) => file.object_path)

          const { error: storageError } = await supabase.storage.from(bucket).remove(paths)
          if (storageError) throw storageError

          const { error: metadataError } = await supabase
            .from('st_files')
            .delete()
            .in('id', ids)

          if (metadataError) throw metadataError
          deletedFiles += ids.length
        }
      }

      // Clean replaced or abandoned profile/server media after 14 days, but
      // only when no user, member, server, channel, role or emoji references it.
      for (;;) {
        const { data: files, error: filesError } = await supabase.rpc(
          'get_duper_orphaned_media_files',
          { p_before: cutoff },
        ).range(0, 499)

        if (filesError) throw filesError
        if (!files?.length) break

        for (let start = 0; start < files.length; start += 100) {
          const batch = files.slice(start, start + 100)
          const ids = batch.map((file: { id: string }) => file.id)
          const paths = batch.map((file: { object_path: string }) => file.object_path)

          const { error: storageError } = await supabase.storage.from(bucket).remove(paths)
          if (storageError) throw storageError

          const { error: metadataError } = await supabase
            .from('st_files')
            .delete()
            .in('id', ids)

          if (metadataError) throw metadataError
          deletedMediaFiles += ids.length
        }
      }

      // Events are a temporary realtime delivery queue, not conversation history.
      const { count: eventCount, error: eventError } = await supabase
        .from('st_events')
        .delete({ count: 'exact' })
        .lt('created_at', cutoff)

      if (eventError) throw eventError
      deletedEvents = eventCount ?? 0

      const result = {
        cutoff,
        retention_days: 14,
        retention_scope: 'server_text_channels_only',
        private_direct_messages_preserved: true,
        group_conversations_preserved: true,
        pinned_messages_preserved: true,
        active_polls_preserved: true,
        system_messages_preserved: true,
        newest_per_channel_preserved: 100,
        deleted_messages: deletedMessages,
        deleted_attachment_files: deletedFiles,
        deleted_unreferenced_media_files: deletedMediaFiles,
        deleted_realtime_events: deletedEvents,
        media_cleanup_scope: ['avatars', 'icons', 'banners', 'backgrounds', 'emojis'],
      }

      const { error: finishError } = await supabase.rpc('finish_duper_maintenance', {
        p_success: true,
        p_deleted_messages: deletedMessages,
        p_deleted_files: deletedFiles + deletedMediaFiles,
        p_result: result,
      })
      if (finishError) throw finishError

      return json({ status: 'completed', ...result })
    } catch (error) {
      await supabase.rpc('finish_duper_maintenance', {
        p_success: false,
        p_deleted_messages: deletedMessages,
        p_deleted_files: deletedFiles + deletedMediaFiles,
        p_result: { error: String(error), cutoff },
      })
      throw error
    }
  } catch (error) {
    console.error('Duper retention cleanup failed', error)
    return json({ error: 'CleanupFailed', detail: String(error) }, 500)
  }
})
