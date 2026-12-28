create extension if not exists pg_cron with schema pg_catalog;
create extension if not exists pg_net with schema extensions;

create schema if not exists app_private;

create table if not exists app_private.duper_maintenance_secret (
  id boolean primary key default true check (id),
  token_hash bytea not null,
  created_at timestamptz not null default now()
);

create table if not exists app_private.duper_maintenance_state (
  id boolean primary key default true check (id),
  last_success_at timestamptz,
  lock_started_at timestamptz,
  last_deleted_messages bigint not null default 0,
  last_deleted_files bigint not null default 0,
  last_result jsonb not null default '{}'::jsonb
);

insert into app_private.duper_maintenance_state(id)
values (true) on conflict (id) do nothing;

create or replace function public.verify_duper_maintenance_secret(p_token text)
returns boolean
language sql
security definer
set search_path = ''
as $$
  select exists (
    select 1
    from app_private.duper_maintenance_secret s
    where s.id = true
      and s.token_hash = extensions.digest(convert_to(coalesce(p_token, ''), 'UTF8'), 'sha256')
  );
$$;

create or replace function public.claim_duper_maintenance()
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_state app_private.duper_maintenance_state%rowtype;
begin
  select * into v_state
  from app_private.duper_maintenance_state
  where id = true
  for update;

  if v_state.last_success_at is not null
     and v_state.last_success_at > now() - interval '14 days' then
    return false;
  end if;

  if v_state.lock_started_at is not null
     and v_state.lock_started_at > now() - interval '45 minutes' then
    return false;
  end if;

  update app_private.duper_maintenance_state
  set lock_started_at = now()
  where id = true;

  return true;
end;
$$;

create or replace function public.finish_duper_maintenance(
  p_success boolean,
  p_deleted_messages bigint default 0,
  p_deleted_files bigint default 0,
  p_result jsonb default '{}'::jsonb
)
returns void
language plpgsql
security definer
set search_path = ''
as $$
begin
  update app_private.duper_maintenance_state
  set
    last_success_at = case when p_success then now() else last_success_at end,
    lock_started_at = null,
    last_deleted_messages = case when p_success then p_deleted_messages else last_deleted_messages end,
    last_deleted_files = case when p_success then p_deleted_files else last_deleted_files end,
    last_result = coalesce(p_result, '{}'::jsonb)
  where id = true;
end;
$$;

revoke all on function public.verify_duper_maintenance_secret(text) from public, anon, authenticated;
revoke all on function public.claim_duper_maintenance() from public, anon, authenticated;
revoke all on function public.finish_duper_maintenance(boolean,bigint,bigint,jsonb) from public, anon, authenticated;

grant execute on function public.verify_duper_maintenance_secret(text) to service_role;
grant execute on function public.claim_duper_maintenance() to service_role;
grant execute on function public.finish_duper_maintenance(boolean,bigint,bigint,jsonb) to service_role;

revoke all on schema app_private from public, anon, authenticated, service_role;
grant usage on schema app_private to service_role;
grant select, insert, update, delete on all tables in schema app_private to service_role;

do $$
declare
  v_token text := encode(extensions.gen_random_bytes(32), 'hex');
begin
  insert into app_private.duper_maintenance_secret(id, token_hash)
  values (true, extensions.digest(convert_to(v_token, 'UTF8'), 'sha256'))
  on conflict (id) do update set token_hash = excluded.token_hash, created_at = now();

  perform vault.create_secret(v_token, 'duper_maintenance_cron_token');
  perform vault.create_secret('https://ldvlnrereotnftfuxmyu.supabase.co', 'duper_maintenance_project_url');
  perform vault.create_secret('sb_publishable_j6u_FBbrQzfkr1kPs2PQCg_exRLSbb_', 'duper_maintenance_apikey');

  perform cron.schedule(
    'duper-cleanup-every-14-days',
    '15 3 * * *',
    $job$
      select net.http_post(
        url := (select decrypted_secret from vault.decrypted_secrets where name = 'duper_maintenance_project_url')
          || '/functions/v1/maintenance',
        headers := jsonb_build_object(
          'Content-Type', 'application/json',
          'apikey', (select decrypted_secret from vault.decrypted_secrets where name = 'duper_maintenance_apikey'),
          'x-maintenance-secret', (select decrypted_secret from vault.decrypted_secrets where name = 'duper_maintenance_cron_token')
        ),
        body := jsonb_build_object('source', 'supabase-cron'),
        timeout_milliseconds := 10000
      );
    $job$
  );
end;
$$;
