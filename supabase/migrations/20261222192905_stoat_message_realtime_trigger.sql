create or replace function public.st_record_message_event()
returns trigger
language plpgsql
security invoker
set search_path = public
as $$
declare
  v_server_id text;
  v_payload jsonb;
begin
  if tg_op = 'DELETE' then
    select server_id into v_server_id from public.st_channels where id = old.channel_id;
    insert into public.st_events(event_type, server_id, channel_id, payload)
    values ('MessageDelete', v_server_id, old.channel_id,
      jsonb_build_object('id', old.id, 'channel', old.channel_id));
    return old;
  end if;

  select server_id into v_server_id from public.st_channels where id = new.channel_id;
  v_payload := to_jsonb(new);

  insert into public.st_events(event_type, server_id, channel_id, payload)
  values (
    case when tg_op = 'INSERT' then 'Message' else 'MessageUpdate' end,
    v_server_id, new.channel_id, v_payload
  );
  return new;
end;
$$;

drop trigger if exists st_messages_realtime_event on public.st_messages;
create trigger st_messages_realtime_event
after insert or update or delete on public.st_messages
for each row execute function public.st_record_message_event();
