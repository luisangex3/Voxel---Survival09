-- DRAFT ONLY: apply on a Supabase development branch after explicit approval.
-- Keep this function callable only by the service-role API Edge Function.
-- The Edge Function validates authenticated moderator permissions and role hierarchy.

create or replace function public.st_ban_member(
  p_server_id text,
  p_user_id text,
  p_moderator_id text,
  p_reason text default null,
  p_delete_message_seconds integer default 0
)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $function$
declare
  v_deleted_messages bigint := 0;
begin
  if p_delete_message_seconds is null
     or p_delete_message_seconds < 0
     or p_delete_message_seconds > 604800 then
    raise exception 'BAN_INVALID_DELETE_MESSAGE_SECONDS';
  end if;

  insert into public.st_bans (
    server_id, user_id, moderator_id, reason
  )
  values (
    p_server_id, p_user_id, p_moderator_id, nullif(trim(p_reason), '')
  )
  on conflict (server_id, user_id) do update
    set moderator_id = excluded.moderator_id,
        reason = excluded.reason,
        created_at = now();

  if p_delete_message_seconds > 0 then
    delete from public.st_messages as message
    using public.st_channels as channel
    where channel.id = message.channel_id
      and channel.server_id = p_server_id
      and message.author_id = p_user_id
      and message.created_at >= now() - make_interval(secs => p_delete_message_seconds);

    get diagnostics v_deleted_messages = row_count;
  end if;

  delete from public.st_members
  where server_id = p_server_id and user_id = p_user_id;

  return jsonb_build_object(
    'deleted_messages', v_deleted_messages,
    'server_id', p_server_id,
    'user_id', p_user_id
  );
end;
$function$;

revoke all on function public.st_ban_member(text, text, text, text, integer)
  from public, anon, authenticated;
grant execute on function public.st_ban_member(text, text, text, text, integer)
  to service_role;
