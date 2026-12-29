-- The mobile and desktop clients use the authenticated Duper Edge API.
-- They do not connect to public application tables with the Supabase anon/authenticated roles.
-- Keep all internal rows private to the service-role API and deny direct PostgREST access.

do $$
declare
  item record;
begin
  for item in
    select n.nspname, c.relname
    from pg_class c
    join pg_namespace n on n.oid = c.relnamespace
    where n.nspname = 'public'
      and c.relkind in ('r', 'p')
      and (c.relname like 'st\_%' escape '\' or c.relname like 'duper\_%' escape '\')
  loop
    execute format(
      'revoke all privileges on table %I.%I from public, anon, authenticated',
      item.nspname,
      item.relname
    );
  end loop;
end;
$$;

-- Prevent future application tables created as postgres from inheriting broad
-- anon/authenticated grants. service_role defaults remain unchanged.
alter default privileges for role postgres in schema public
  revoke all privileges on tables from anon, authenticated;
alter default privileges for role postgres in schema public
  revoke all privileges on sequences from anon, authenticated;
alter default privileges for role postgres in schema public
  revoke execute on functions from anon, authenticated;
