-- DRAFT ONLY: create this through `supabase migration new duper_polls`
-- and apply it on a Supabase development branch before production.
-- API access is intentionally restricted to the service_role used by the
-- authenticated Duper Edge Function. No anon/authenticated table policies.

create table public.st_polls (
  id text primary key,
  message_id text not null unique references public.st_messages(id) on delete cascade,
  channel_id text not null references public.st_channels(id) on delete cascade,
  created_by text not null references public.st_users(id) on delete cascade,
  question text not null check (char_length(question) between 1 and 300),
  allow_multiselect boolean not null default false,
  expires_at timestamptz not null,
  closed_at timestamptz,
  created_at timestamptz not null default now()
);

create table public.st_poll_options (
  id text primary key,
  poll_id text not null references public.st_polls(id) on delete cascade,
  label text not null check (char_length(label) between 1 and 55),
  position smallint not null check (position between 0 and 9),
  unique (poll_id, position),
  unique (poll_id, id)
);

create table public.st_poll_votes (
  poll_id text not null,
  option_id text not null,
  user_id text not null references public.st_users(id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (poll_id, option_id, user_id),
  constraint st_poll_votes_option_fkey
    foreign key (poll_id, option_id)
    references public.st_poll_options(poll_id, id)
    on delete cascade
);

create index st_polls_channel_created_idx
  on public.st_polls (channel_id, created_at desc);
create index st_poll_options_poll_position_idx
  on public.st_poll_options (poll_id, position);
create index st_poll_votes_poll_option_idx
  on public.st_poll_votes (poll_id, option_id);
create index st_poll_votes_poll_user_idx
  on public.st_poll_votes (poll_id, user_id);

alter table public.st_polls enable row level security;
alter table public.st_poll_options enable row level security;
alter table public.st_poll_votes enable row level security;

revoke all on table public.st_polls, public.st_poll_options, public.st_poll_votes
  from anon, authenticated;
grant select, insert, update, delete on table
  public.st_polls, public.st_poll_options, public.st_poll_votes
  to service_role;

create or replace function public.st_create_poll_message(
  p_message_id text,
  p_poll_id text,
  p_channel_id text,
  p_user_id text,
  p_nonce text,
  p_question text,
  p_allow_multiselect boolean,
  p_expires_at timestamptz,
  p_options jsonb,
  p_poll_embed jsonb
)
returns public.st_messages
language plpgsql
security invoker
set search_path = ''
as $function$
declare
  v_message public.st_messages%rowtype;
  v_option_count integer;
begin
  if p_message_id is null or p_poll_id is null or p_channel_id is null or p_user_id is null then
    raise exception 'POLL_INVALID_INPUT';
  end if;
  if p_question is null or char_length(p_question) < 1 or char_length(p_question) > 300 then
    raise exception 'POLL_INVALID_QUESTION';
  end if;
  if p_expires_at is null or p_expires_at <= now() or p_expires_at > now() + interval '7 days' then
    raise exception 'POLL_INVALID_EXPIRY';
  end if;
  if jsonb_typeof(p_options) <> 'array' then
    raise exception 'POLL_INVALID_OPTIONS';
  end if;

  v_option_count := jsonb_array_length(p_options);
  if v_option_count < 2 or v_option_count > 10 then
    raise exception 'POLL_INVALID_OPTIONS';
  end if;

  insert into public.st_messages (
    id, channel_id, author_id, content, nonce, replies, attachments, embeds, mentions
  )
  values (
    p_message_id, p_channel_id, p_user_id, null, p_nonce,
    '[]'::jsonb, '[]'::jsonb, jsonb_build_array(p_poll_embed), '[]'::jsonb
  )
  returning * into v_message;

  insert into public.st_polls (
    id, message_id, channel_id, created_by, question, allow_multiselect, expires_at
  )
  values (
    p_poll_id, p_message_id, p_channel_id, p_user_id, p_question,
    coalesce(p_allow_multiselect, false), p_expires_at
  );

  insert into public.st_poll_options (id, poll_id, label, position)
  select
    option_row.id,
    p_poll_id,
    option_row.label,
    option_row.position
  from jsonb_to_recordset(p_options) as option_row(
    id text,
    label text,
    position smallint
  );

  update public.st_channels
  set last_message_id = p_message_id
  where id = p_channel_id;

  return v_message;
end;
$function$;

create or replace function public.st_cast_poll_vote(
  p_poll_id text,
  p_option_id text,
  p_user_id text
)
returns void
language plpgsql
security invoker
set search_path = ''
as $function$
declare
  v_poll public.st_polls%rowtype;
  v_option_exists boolean;
begin
  select *
  into v_poll
  from public.st_polls
  where id = p_poll_id
  for update;

  if not found then
    raise exception 'POLL_NOT_FOUND';
  end if;
  if v_poll.closed_at is not null or v_poll.expires_at <= now() then
    raise exception 'POLL_CLOSED';
  end if;

  select exists (
    select 1
    from public.st_poll_options
    where poll_id = p_poll_id and id = p_option_id
  ) into v_option_exists;

  if not v_option_exists then
    raise exception 'POLL_OPTION_NOT_FOUND';
  end if;

  if not v_poll.allow_multiselect then
    delete from public.st_poll_votes
    where poll_id = p_poll_id and user_id = p_user_id;
  end if;

  insert into public.st_poll_votes (poll_id, option_id, user_id)
  values (p_poll_id, p_option_id, p_user_id)
  on conflict (poll_id, option_id, user_id) do nothing;
end;
$function$;

revoke all on function public.st_create_poll_message(
  text, text, text, text, text, text, boolean, timestamptz, jsonb, jsonb
) from public, anon, authenticated;
grant execute on function public.st_create_poll_message(
  text, text, text, text, text, text, boolean, timestamptz, jsonb, jsonb
) to service_role;

revoke all on function public.st_cast_poll_vote(text, text, text)
  from public, anon, authenticated;
grant execute on function public.st_cast_poll_vote(text, text, text)
  to service_role;

create or replace function public.st_remove_poll_vote(
  p_poll_id text,
  p_option_id text,
  p_user_id text
)
returns void
language plpgsql
security invoker
set search_path = ''
as $function$
declare
  v_poll public.st_polls%rowtype;
begin
  select *
  into v_poll
  from public.st_polls
  where id = p_poll_id
  for update;

  if not found then
    raise exception 'POLL_NOT_FOUND';
  end if;
  if v_poll.closed_at is not null or v_poll.expires_at <= now() then
    raise exception 'POLL_CLOSED';
  end if;

  delete from public.st_poll_votes
  where poll_id = p_poll_id
    and option_id = p_option_id
    and user_id = p_user_id;
end;
$function$;

revoke all on function public.st_remove_poll_vote(text, text, text)
  from public, anon, authenticated;
grant execute on function public.st_remove_poll_vote(text, text, text)
  to service_role;


create or replace function public.st_end_poll(
  p_poll_id text
)
returns void
language plpgsql
security invoker
set search_path = ''
as $function$
declare
  v_poll public.st_polls%rowtype;
begin
  select *
  into v_poll
  from public.st_polls
  where id = p_poll_id
  for update;

  if not found then
    raise exception 'POLL_NOT_FOUND';
  end if;

  update public.st_polls
  set closed_at = coalesce(closed_at, now())
  where id = p_poll_id;
end;
$function$;

revoke all on function public.st_end_poll(text)
  from public, anon, authenticated;
grant execute on function public.st_end_poll(text)
  to service_role;
