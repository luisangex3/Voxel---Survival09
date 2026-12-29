-- Remove unreferenced profile/server media only after the same 14-day grace period.
-- Referenced assets remain available to users, members, servers, channels, roles and emojis.

create or replace function public.get_duper_orphaned_media_files(p_before timestamptz)
returns table(id text, object_path text, tag text)
language sql
stable
security definer
set search_path = ''
as $$
  select f.id, f.object_path, f.tag
  from public.st_files f
  where f.tag in ('avatars', 'icons', 'banners', 'backgrounds', 'emojis')
    and f.created_at < p_before
    and not exists (
      select 1 from public.st_users u where u.avatar_id = f.id
    )
    and not exists (
      select 1 from public.st_users u where u.profile->>'background' = f.id
    )
    and not exists (
      select 1 from public.st_members m where m.avatar_id = f.id
    )
    and not exists (
      select 1 from public.st_servers s where s.icon_id = f.id or s.banner_id = f.id
    )
    and not exists (
      select 1 from public.st_channels c where c.icon_id = f.id or c.banner_id = f.id
    )
    and not exists (
      select 1 from public.st_emojis e where e.file_id = f.id
    )
    and not exists (
      select 1
      from public.st_servers s
      cross join lateral jsonb_each(
        case
          when jsonb_typeof(s.roles) = 'object' then s.roles
          else '{}'::jsonb
        end
      ) role
      where role.value->>'icon' = f.id
    )
  order by f.created_at, f.id;
$$;

revoke all on function public.get_duper_orphaned_media_files(timestamptz) from public;
revoke all on function public.get_duper_orphaned_media_files(timestamptz) from anon, authenticated;
grant execute on function public.get_duper_orphaned_media_files(timestamptz) to service_role;
