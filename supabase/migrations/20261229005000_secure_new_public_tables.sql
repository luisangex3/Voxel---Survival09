-- Extend the existing public-schema guard so new application tables created by postgres
-- cannot silently regain anon/authenticated table grants.
create or replace function public.rls_auto_enable()
returns event_trigger
language plpgsql
security definer
set search_path to 'pg_catalog'
as $function$
declare
  cmd record;
  tbl name;
begin
  for cmd in
    select *
    from pg_event_trigger_ddl_commands()
    where command_tag in ('CREATE TABLE', 'CREATE TABLE AS', 'SELECT INTO')
      and object_type in ('table', 'partitioned table')
  loop
    if cmd.schema_name = 'public' then
      begin
        select c.relname into tbl
        from pg_catalog.pg_class c
        where c.oid = cmd.objid;

        execute format(
          'alter table if exists %I.%I enable row level security',
          cmd.schema_name, tbl
        );
        raise log 'rls_auto_enable: enabled RLS on %', cmd.object_identity;
      exception when others then
        raise log 'rls_auto_enable: failed to enable RLS on %', cmd.object_identity;
      end;

      begin
        execute format(
          'revoke all privileges on table %I.%I from public, anon, authenticated',
          cmd.schema_name, tbl
        );
        raise log 'rls_auto_enable: revoked direct client grants on %', cmd.object_identity;
      exception when others then
        raise log 'rls_auto_enable: could not revoke direct client grants on %', cmd.object_identity;
      end;
    else
      raise log 'rls_auto_enable: skip % (schema is not public)', cmd.object_identity;
    end if;
  end loop;
end;
$function$;
