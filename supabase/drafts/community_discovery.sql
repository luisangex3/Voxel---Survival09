-- Applied to Supabase project ldvlnrereotnftfuxmyu as migration duper_community_discovery.
-- Public servers remain opt-in: discoverable defaults to false in the existing schema.

alter table public.st_servers
  add column if not exists discovery_category text,
  add column if not exists discovery_tags text[] not null default '{}',
  add column if not exists discoverable_at timestamptz,
  add column if not exists member_count bigint not null default 0;

update public.st_servers s
set member_count = (
  select count(*)::bigint
  from public.st_members m
  where m.server_id = s.id
);

update public.st_servers
set discoverable_at = coalesce(discoverable_at, created_at)
where discoverable = true;

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'st_servers_discovery_category_check'
      and conrelid = 'public.st_servers'::regclass
  ) then
    alter table public.st_servers
      add constraint st_servers_discovery_category_check
      check (
        discovery_category is null or discovery_category in (
          'gaming', 'anime', 'technology', 'programming', 'education',
          'music', 'entertainment', 'art', 'science', 'community', 'other'
        )
      );
  end if;

  if not exists (
    select 1 from pg_constraint
    where conname = 'st_servers_discovery_tags_check'
      and conrelid = 'public.st_servers'::regclass
  ) then
    alter table public.st_servers
      add constraint st_servers_discovery_tags_check
      check (cardinality(discovery_tags) <= 5);
  end if;

  if not exists (
    select 1 from pg_constraint
    where conname = 'st_servers_member_count_nonnegative'
      and conrelid = 'public.st_servers'::regclass
  ) then
    alter table public.st_servers
      add constraint st_servers_member_count_nonnegative
      check (member_count >= 0);
  end if;
end
$$;

create index if not exists st_servers_discovery_popular_idx
  on public.st_servers (member_count desc, discoverable_at desc)
  where discoverable = true;

create index if not exists st_servers_discovery_category_idx
  on public.st_servers (discovery_category, member_count desc, discoverable_at desc)
  where discoverable = true;

create or replace function public.st_sync_server_member_count()
returns trigger
language plpgsql
as $$
begin
  if tg_op = 'INSERT' then
    update public.st_servers
      set member_count = member_count + 1
      where id = new.server_id;
    return new;
  elsif tg_op = 'DELETE' then
    update public.st_servers
      set member_count = greatest(0, member_count - 1)
      where id = old.server_id;
    return old;
  end if;
  return null;
end;
$$;

drop trigger if exists st_members_sync_server_member_count on public.st_members;
create trigger st_members_sync_server_member_count
  after insert or delete on public.st_members
  for each row execute function public.st_sync_server_member_count();
