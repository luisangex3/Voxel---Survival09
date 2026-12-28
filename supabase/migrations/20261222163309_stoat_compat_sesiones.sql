create table public.st_sessions(
  token_hash text primary key,
  auth_id uuid not null references auth.users on delete cascade,
  created_at timestamptz not null default now()
);
create index on public.st_sessions(auth_id);
alter table public.st_sessions enable row level security;
revoke all on public.st_sessions from anon, authenticated;
