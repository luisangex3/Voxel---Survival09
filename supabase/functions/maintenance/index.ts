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
    let deletedEvents = 0

    try {
      // Only server text-channel messages are eligible. Direct messages,
      // group conversations, pinned messages, and active polls are preserved.
      // The database function enforces the scope before any IDs reach this worker.
      for (;;) {
        const { data: rows, error: readError } = await supabase.rpc(
          'get_duper_expired_server_message_ids',
          { p_before: cutoff, p_limit: 500 },
        )

        if (readError) throw readError
        if (!rows?.length) break

        const ids = rows.map((row: { id: string }) => row.id)
        const { error: deleteError } = await supabase
          .from('st_messages')
          .delete()
          .in('id', ids)

        if (deleteError) throw deleteError
        deletedMessages += ids.length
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
        deleted_messages: deletedMessages,
        deleted_attachment_files: deletedFiles,
        deleted_realtime_events: deletedEvents,
        preserved_file_tags: ['avatars', 'icons', 'banners', 'backgrounds', 'emojis'],
      }

      const { error: finishError } = await supabase.rpc('finish_duper_maintenance', {
        p_success: true,
        p_deleted_messages: deletedMessages,
        p_deleted_files: deletedFiles,
        p_result: result,
      })
      if (finishError) throw finishError

      return json({ status: 'completed', ...result })
    } catch (error) {
      await supabase.rpc('finish_duper_maintenance', {
        p_success: false,
        p_deleted_messages: deletedMessages,
        p_deleted_files: deletedFiles,
        p_result: { error: String(error), cutoff },
      })
      throw error
    }
  } catch (error) {
    console.error('Duper retention cleanup failed', error)
    return json({ error: 'CleanupFailed', detail: String(error) }, 500)
  }
})
