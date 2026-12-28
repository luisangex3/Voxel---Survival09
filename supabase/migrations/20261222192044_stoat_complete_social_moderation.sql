alter table public.st_users
  add column if not exists badges bigint not null default 0,
  add column if not exists relations jsonb not null default '[]'::jsonb,
  add column if not exists privileged boolean not null default false,
  add column if not exists bot jsonb,
  add column if not exists email text;

alter table public.st_servers
  add column if not exists system_messages jsonb not null default '{}'::jsonb,
  add column if not exists flags bigint not null default 0,
  add column if not exists analytics boolean not null default false,
  add column if not exists discoverable boolean not null default false,
  add column if not exists nsfw boolean not null default false;

alter table public.st_channels
  add column if not exists user_id text,
  add column if not exists recipients jsonb not null default '[]'::jsonb,
  add column if not exists role_permissions jsonb not null default '{}'::jsonb,
  add column if not exists icon_id text,
  add column if not exists banner_id text,
  add column if not exists active boolean not null default true;

alter table public.st_messages
  add column if not exists masquerade jsonb,
  add column if not exists system jsonb,
  add column if not exists webhook jsonb,
  add column if not exists interactions jsonb,
  add column if not exists flags integer not null default 0;

alter table public.st_sessions
  add column if not exists id text,
  add column if not exists name text not null default 'Android',
  add column if not exists last_active_at timestamptz not null default now();
update public.st_sessions set id = gen_random_uuid()::text where id is null;
alter table public.st_sessions alter column id set not null;
create unique index if not exists st_sessions_id_idx on public.st_sessions(id);

create table if not exists public.st_relations (
  user_id text not null references public.st_users(id) on delete cascade,
  target_user_id text not null references public.st_users(id) on delete cascade,
  status text not null check (status in ('Outgoing','Incoming','Friend','Blocked')),
  created_at timestamptz not null default now(),
  primary key (user_id,target_user_id),
  check (user_id <> target_user_id)
);

create table if not exists public.st_bans (
  server_id text not null references public.st_servers(id) on delete cascade,
  user_id text not null references public.st_users(id) on delete cascade,
  moderator_id text references public.st_users(id) on delete set null,
  reason text,
  created_at timestamptz not null default now(),
  primary key (server_id,user_id)
);

create table if not exists public.st_invites (
  code text primary key,
  server_id text not null references public.st_servers(id) on delete cascade,
  channel_id text not null references public.st_channels(id) on delete cascade,
  creator_id text not null references public.st_users(id) on delete cascade,
  uses bigint not null default 0,
  max_uses bigint,
  expires_at timestamptz,
  created_at timestamptz not null default now()
);

create table if not exists public.st_reports (
  id text primary key,
  reporter_id text not null references public.st_users(id) on delete cascade,
  report_type text not null,
  target_id text not null,
  report_reason text not null,
  additional_context text,
  created_at timestamptz not null default now()
);

create table if not exists public.st_push_subscriptions (
  user_id text not null references public.st_users(id) on delete cascade,
  endpoint text not null,
  auth_secret text,
  p256dh text,
  updated_at timestamptz not null default now(),
  primary key (user_id,endpoint)
);

create table if not exists public.st_emojis (
  id text primary key,
  creator_id text not null references public.st_users(id) on delete cascade,
  server_id text references public.st_servers(id) on delete cascade,
  name text not null,
  animated boolean not null default false,
  nsfw boolean not null default false,
  file_id text references public.st_files(id) on delete set null,
  created_at timestamptz not null default now()
);

create index if not exists st_relations_target_idx on public.st_relations(target_user_id,status);
create index if not exists st_bans_server_idx on public.st_bans(server_id);
create index if not exists st_invites_server_idx on public.st_invites(server_id);
create index if not exists st_reports_created_idx on public.st_reports(created_at desc);
create index if not exists st_emojis_server_idx on public.st_emojis(server_id);

alter table public.st_relations enable row level security;
alter table public.st_bans enable row level security;
alter table public.st_invites enable row level security;
alter table public.st_reports enable row level security;
alter table public.st_push_subscriptions enable row level security;
alter table public.st_emojis enable row level security;

insert into storage.buckets (id,name,public,file_size_limit)
values ('duper-files','duper-files',false,52428800)
on conflict (id) do update set public=false,file_size_limit=excluded.file_size_limit;
