create or replace function public.get_duper_orphaned_attachment_files(p_before timestamptz)
returns table(id text, object_path text)
language sql
security definer
set search_path = ''
as $$
  select f.id, f.object_path
  from public.st_files f
  where f.tag = 'attachments'
    and f.created_at < p_before
    and not exists (
      select 1
      from public.st_messages m
      where
        m.attachments @> jsonb_build_array(jsonb_build_object('_id', f.id))
        or m.attachments @> jsonb_build_array(f.id)
    );
$$;
revoke all on function public.get_duper_orphaned_attachment_files(timestamptz) from public, anon, authenticated;
grant execute on function public.get_duper_orphaned_attachment_files(timestamptz) to service_role;
