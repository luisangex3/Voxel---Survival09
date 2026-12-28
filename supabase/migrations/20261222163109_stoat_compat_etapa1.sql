create table public.st_users(
  id text primary key,
  auth_id uuid not null unique references auth.users on delete cascade,
  username text not null,
  discriminator text not null default '0001',
  display_name text,
  unique(username, discriminator)
);
create table public.st_servers(
  id text primary key,
  owner_id text not null references public.st_users on delete cascade,
  name text not null
);
create table public.st_channels(
  id text primary key,
  server_id text references public.st_servers on delete cascade,
  channel_type text not null default 'TextChannel',
  name text
);
create table public.st_members(
  server_id text references public.st_servers on delete cascade,
  user_id text references public.st_users on delete cascade,
  joined_at timestamptz not null default now(),
  primary key(server_id, user_id)
);
create table public.st_messages(
  id text primary key,
  channel_id text not null references public.st_channels on delete cascade,
  author_id text not null references public.st_users on delete cascade,
  content text check (char_length(content) <= 2000),
  edited_at timestamptz
);
create index on public.st_messages(channel_id, id desc);
alter table public.st_users enable row level security;
alter table public.st_servers enable row level security;
alter table public.st_channels enable row level security;
alter table public.st_members enable row level security;
alter table public.st_messages enable row level security;
revoke all on public.st_users, public.st_servers, public.st_channels, public.st_members, public.st_messages from anon, authenticated;
