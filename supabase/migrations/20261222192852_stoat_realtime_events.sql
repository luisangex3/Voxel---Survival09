create table if not exists public.st_events (
  id bigint generated always as identity primary key,
  event_type text not null,
  user_id text references public.st_users(id) on delete cascade,
  server_id text references public.st_servers(id) on delete cascade,
  channel_id text references public.st_channels(id) on delete cascade,
  payload jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists st_events_created_id_idx on public.st_events(id);
create index if not exists st_events_user_id_idx on public.st_events(user_id,id);
create index if not exists st_events_server_id_idx on public.st_events(server_id,id);
create index if not exists st_events_channel_id_idx on public.st_events(channel_id,id);
alter table public.st_events enable row level security;
