create table if not exists public.st_polls (
  id text primary key,
  message_id text not null unique references public.st_messages(id) on delete cascade,
  channel_id text not null references public.st_channels(id) on delete cascade,
  created_by text not null references public.st_users(id) on delete cascade,
  question text not null check (char_length(question) between 1 and 300),
  allow_multiselect boolean not null default false,
  expires_at timestamptz,
  closed_at timestamptz,
  created_at timestamptz not null default now()
);

create index if not exists st_polls_channel_created_idx
  on public.st_polls(channel_id, created_at desc);

create table if not exists public.st_poll_options (
  id text primary key,
  poll_id text not null references public.st_polls(id) on delete cascade,
  label text not null check (char_length(label) between 1 and 55),
  position integer not null check (position between 0 and 9),
  constraint st_poll_options_poll_id_id_unique unique (poll_id, id),
  constraint st_poll_options_position_unique unique (poll_id, position)
);

create table if not exists public.st_poll_votes (
  poll_id text not null references public.st_polls(id) on delete cascade,
  option_id text not null,
  user_id text not null references public.st_users(id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (poll_id, option_id, user_id),
  constraint st_poll_votes_option_fk
    foreign key (poll_id, option_id)
    references public.st_poll_options(poll_id, id)
    on delete cascade
);

create index if not exists st_poll_votes_poll_user_idx
  on public.st_poll_votes(poll_id, user_id);

alter table public.st_polls enable row level security;
alter table public.st_poll_options enable row level security;
alter table public.st_poll_votes enable row level security;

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
security definer
set search_path = public, pg_temp
as $$
declare
  v_message public.st_messages;
  v_option jsonb;
  v_count integer;
begin
  if p_message_id is null or p_poll_id is null or p_channel_id is null or p_user_id is null then
    raise exception 'INVALID_POLL';
  end if;
  if p_question is null or char_length(trim(p_question)) not between 1 and 300 then
    raise exception 'INVALID_POLL';
  end if;
  if jsonb_typeof(p_options) <> 'array' then
    raise exception 'INVALID_POLL_OPTIONS';
  end if;

  v_count := jsonb_array_length(p_options);
  if v_count < 2 or v_count > 10 then
    raise exception 'INVALID_POLL_OPTIONS';
  end if;

  insert into public.st_messages (
    id, channel_id, author_id, content, nonce,
    attachments, reactions, replies, embeds, mentions, pinned, flags
  ) values (
    p_message_id, p_channel_id, p_user_id, null, nullif(p_nonce, ''),
    '[]'::jsonb, '{}'::jsonb, '[]'::jsonb,
    jsonb_build_array(p_poll_embed), '[]'::jsonb, false, 0
  )
  returning * into v_message;

  insert into public.st_polls (
    id, message_id, channel_id, created_by, question,
    allow_multiselect, expires_at
  ) values (
    p_poll_id, p_message_id, p_channel_id, p_user_id, trim(p_question),
    coalesce(p_allow_multiselect, false), p_expires_at
  );

  for v_option in select value from jsonb_array_elements(p_options)
  loop
    if coalesce(trim(v_option->>'id'), '') = ''
       or char_length(trim(coalesce(v_option->>'label', ''))) not between 1 and 55 then
      raise exception 'INVALID_POLL_OPTION';
    end if;

    insert into public.st_poll_options (id, poll_id, label, position)
    values (
      trim(v_option->>'id'),
      p_poll_id,
      trim(v_option->>'label'),
      greatest(0, least(9, coalesce((v_option->>'position')::integer, 0)))
    );
  end loop;

  update public.st_channels
  set last_message_id = p_message_id
  where id = p_channel_id;

  return v_message;
end;
$$;

create or replace function public.st_cast_poll_vote(
  p_poll_id text,
  p_option_id text,
  p_user_id text
)
returns void
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_allow_multiselect boolean;
  v_expires_at timestamptz;
  v_closed_at timestamptz;
begin
  select allow_multiselect, expires_at, closed_at
    into v_allow_multiselect, v_expires_at, v_closed_at
  from public.st_polls
  where id = p_poll_id
  for update;

  if not found then
    raise exception 'POLL_NOT_FOUND';
  end if;
  if v_closed_at is not null or (v_expires_at is not null and v_expires_at <= now()) then
    raise exception 'POLL_CLOSED';
  end if;
  if not exists (
    select 1 from public.st_poll_options
    where poll_id = p_poll_id and id = p_option_id
  ) then
    raise exception 'POLL_OPTION_NOT_FOUND';
  end if;

  if not v_allow_multiselect then
    delete from public.st_poll_votes
    where poll_id = p_poll_id and user_id = p_user_id;
  end if;

  insert into public.st_poll_votes (poll_id, option_id, user_id)
  values (p_poll_id, p_option_id, p_user_id)
  on conflict (poll_id, option_id, user_id) do nothing;
end;
$$;

create or replace function public.st_remove_poll_vote(
  p_poll_id text,
  p_option_id text,
  p_user_id text
)
returns void
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_expires_at timestamptz;
  v_closed_at timestamptz;
begin
  select expires_at, closed_at
    into v_expires_at, v_closed_at
  from public.st_polls
  where id = p_poll_id
  for update;

  if not found then
    raise exception 'POLL_NOT_FOUND';
  end if;
  if v_closed_at is not null or (v_expires_at is not null and v_expires_at <= now()) then
    raise exception 'POLL_CLOSED';
  end if;
  if not exists (
    select 1 from public.st_poll_options
    where poll_id = p_poll_id and id = p_option_id
  ) then
    raise exception 'POLL_OPTION_NOT_FOUND';
  end if;

  delete from public.st_poll_votes
  where poll_id = p_poll_id and option_id = p_option_id and user_id = p_user_id;
end;
$$;

create or replace function public.st_end_poll(p_poll_id text)
returns void
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  update public.st_polls
  set closed_at = coalesce(closed_at, now())
  where id = p_poll_id;

  if not found then
    raise exception 'POLL_NOT_FOUND';
  end if;
end;
$$;

revoke all on function public.st_create_poll_message(text, text, text, text, text, text, boolean, timestamptz, jsonb, jsonb) from public, anon, authenticated;
revoke all on function public.st_cast_poll_vote(text, text, text) from public, anon, authenticated;
revoke all on function public.st_remove_poll_vote(text, text, text) from public, anon, authenticated;
revoke all on function public.st_end_poll(text) from public, anon, authenticated;

grant execute on function public.st_create_poll_message(text, text, text, text, text, text, boolean, timestamptz, jsonb, jsonb) to service_role;
grant execute on function public.st_cast_poll_vote(text, text, text) to service_role;
grant execute on function public.st_remove_poll_vote(text, text, text) to service_role;
grant execute on function public.st_end_poll(text) to service_role;

grant all on public.st_polls, public.st_poll_options, public.st_poll_votes to service_role;
