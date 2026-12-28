create table public.duper_users(
  id uuid primary key references auth.users on delete cascade,
  username text unique not null check (char_length(username) between 3 and 30)
);
create table public.duper_messages(
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references public.duper_users on delete cascade,
  channel text not null check (channel in ('general','juegos','memes')),
  content text not null check (char_length(content) between 1 and 2000),
  created_at timestamptz not null default now()
);
create index on public.duper_messages(channel, id desc);
create index on public.duper_messages(user_id);
create function public.duper_new_user() returns trigger language plpgsql security definer set search_path = '' as $$
begin
  if new.raw_user_meta_data->>'username' is not null then
    insert into public.duper_users values (new.id, new.raw_user_meta_data->>'username');
  end if;
  return new;
end $$;
revoke execute on function public.duper_new_user() from public, anon, authenticated;
create trigger duper_on_signup after insert on auth.users for each row execute function public.duper_new_user();
alter table public.duper_users enable row level security;
alter table public.duper_messages enable row level security;
revoke all on public.duper_users, public.duper_messages from anon, authenticated;
grant select on public.duper_users to authenticated;
grant select, insert on public.duper_messages to authenticated;
create policy ver_usuarios on public.duper_users for select to authenticated using (true);
create policy ver_mensajes on public.duper_messages for select to authenticated using (true);
create policy enviar on public.duper_messages for insert to authenticated with check (user_id = (select auth.uid()));
