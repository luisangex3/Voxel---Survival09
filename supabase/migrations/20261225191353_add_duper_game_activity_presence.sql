create table if not exists public.st_game_activity (
  user_id text primary key references public.st_users(id) on delete cascade,
  game_name text not null check (char_length(game_name) between 1 and 80),
  package_name text not null check (char_length(package_name) between 3 and 255),
  started_at timestamptz not null,
  last_seen_at timestamptz not null default now()
);

create index if not exists st_game_activity_last_seen_at_idx
  on public.st_game_activity (last_seen_at);

alter table public.st_game_activity enable row level security;

revoke all on table public.st_game_activity from anon, authenticated;
grant all on table public.st_game_activity to service_role;
