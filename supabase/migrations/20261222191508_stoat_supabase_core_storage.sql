alter table public.st_users
  add column if not exists pronouns text,
  add column if not exists avatar_id text,
  add column if not exists status jsonb not null default '{}'::jsonb,
  add column if not exists profile jsonb not null default '{}'::jsonb,
  add column if not exists flags bigint not null default 0,
  add column if not exists created_at timestamptz not null default now();

alter table public.st_servers
  add column if not exists description text,
  add column if not exists default_permissions bigint not null default 7340032,
  add column if not exists categories jsonb not null default '[]'::jsonb,
  add column if not exists roles jsonb not null default '{}'::jsonb,
  add column if not exists icon_id text,
  add column if not exists banner_id text,
  add column if not exists created_at timestamptz not null default now();

alter table public.st_channels
  add column if not exists owner_id text,
  add column if not exists description text,
  add column if not exists last_message_id text,
  add column if not exists permissions bigint,
  add column if not exists default_permissions jsonb,
  add column if not exists slowmode bigint not null default 0,
  add column if not exists nsfw boolean not null default false,
  add column if not exists created_at timestamptz not null default now();

alter table public.st_members
  add column if not exists nickname text,
  add column if not exists pronouns text,
  add column if not exists avatar_id text,
  add column if not exists roles jsonb not null default '[]'::jsonb,
  add column if not exists timeout_until timestamptz;

alter table public.st_messages
  add column if not exists attachments jsonb not null default '[]'::jsonb,
  add column if not exists reactions jsonb not null default '{}'::jsonb,
  add column if not exists replies jsonb not null default '[]'::jsonb,
  add column if not exists embeds jsonb not null default '[]'::jsonb,
  add column if not exists mentions jsonb not null default '[]'::jsonb,
  add column if not exists pinned boolean not null default false,
  add column if not exists created_at timestamptz not null default now();

create table if not exists public.st_channel_recipients (
  channel_id text not null references public.st_channels(id) on delete cascade,
  user_id text not null references public.st_users(id) on delete cascade,
  joined_at timestamptz not null default now(),
  primary key (channel_id, user_id)
);

create table if not exists public.st_settings (
  auth_id uuid not null references auth.users(id) on delete cascade,
  setting_key text not null,
  setting_value text not null,
  updated_at bigint not null,
  primary key (auth_id, setting_key)
);

create table if not exists public.st_unreads (
  channel_id text not null references public.st_channels(id) on delete cascade,
  user_id text not null references public.st_users(id) on delete cascade,
  last_id text,
  mentions jsonb not null default '[]'::jsonb,
  updated_at timestamptz not null default now(),
  primary key (channel_id, user_id)
);

create table if not exists public.st_files (
  id text primary key,
  tag text not null,
  owner_id text references public.st_users(id) on delete set null,
  filename text not null,
  object_path text not null unique,
  content_type text not null default 'application/octet-stream',
  size bigint not null default 0,
  created_at timestamptz not null default now()
);

create table if not exists public.st_reactions (
  message_id text not null references public.st_messages(id) on delete cascade,
  user_id text not null references public.st_users(id) on delete cascade,
  emoji text not null,
  created_at timestamptz not null default now(),
  primary key (message_id, user_id, emoji)
);

create table if not exists public.st_pins (
  channel_id text not null references public.st_channels(id) on delete cascade,
  message_id text not null references public.st_messages(id) on delete cascade,
  pinned_by text references public.st_users(id) on delete set null,
  created_at timestamptz not null default now(),
  primary key (channel_id, message_id)
);

create index if not exists st_messages_channel_id_id_idx
  on public.st_messages(channel_id, id desc);
create index if not exists st_members_user_id_idx
  on public.st_members(user_id);
create index if not exists st_channel_recipients_user_id_idx
  on public.st_channel_recipients(user_id);
create index if not exists st_files_tag_id_idx
  on public.st_files(tag, id);
create index if not exists st_unreads_user_id_idx
  on public.st_unreads(user_id);

alter table public.st_channel_recipients enable row level security;
alter table public.st_settings enable row level security;
alter table public.st_unreads enable row level security;
alter table public.st_files enable row level security;
alter table public.st_reactions enable row level security;
alter table public.st_pins enable row level security;

insert into storage.buckets (id, name, public, file_size_limit)
values ('duper-files', 'duper-files', false, 52428800)
on conflict (id) do update set public = false, file_size_limit = excluded.file_size_limit;
