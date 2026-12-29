-- Duper Admin Console: one-time production setup.
-- Run in Supabase SQL Editor after reviewing. No public/browser role gets access.

begin;

create table if not exists public.duper_admin_owners (
  auth_user_id uuid primary key references auth.users(id) on delete cascade,
  is_active boolean not null default true,
  note text,
  created_at timestamptz not null default now(),
  created_by uuid references auth.users(id) on delete set null
);

create table if not exists public.duper_admin_report_state (
  report_id text primary key references public.st_reports(id) on delete cascade,
  status text not null default 'open'
    check (status in ('open', 'reviewing', 'resolved', 'dismissed')),
  assigned_to uuid references auth.users(id) on delete set null,
  resolution_note text,
  updated_by uuid references auth.users(id) on delete set null,
  updated_at timestamptz not null default now(),
  resolved_at timestamptz
);

create table if not exists public.duper_admin_audit (
  id bigint generated always as identity primary key,
  actor_auth_id uuid references auth.users(id) on delete set null,
  action text not null,
  target_type text,
  target_id text,
  reason text,
  before_data jsonb,
  after_data jsonb,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create or replace view public.duper_admin_reports as
select
  r.id, r.reporter_id, r.report_type, r.target_id,
  r.report_reason, r.additional_context, r.created_at,
  coalesce(s.status, 'open') as status,
  s.assigned_to, s.resolution_note, s.updated_by, s.updated_at, s.resolved_at
from public.st_reports r
left join public.duper_admin_report_state s on s.report_id = r.id;

create index if not exists duper_admin_report_state_status_updated_idx
  on public.duper_admin_report_state(status, updated_at desc);
create index if not exists duper_admin_audit_created_idx
  on public.duper_admin_audit(created_at desc);
create index if not exists duper_admin_audit_target_idx
  on public.duper_admin_audit(target_type, target_id, created_at desc);

alter table public.duper_admin_owners enable row level security;
alter table public.duper_admin_report_state enable row level security;
alter table public.duper_admin_audit enable row level security;

revoke all on table public.duper_admin_owners from public, anon, authenticated;
revoke all on table public.duper_admin_report_state from public, anon, authenticated;
revoke all on table public.duper_admin_audit from public, anon, authenticated;
revoke all on table public.duper_admin_reports from public, anon, authenticated;
grant select, insert, update, delete on table public.duper_admin_owners to service_role;
grant select, insert, update, delete on table public.duper_admin_report_state to service_role;
grant select, insert on table public.duper_admin_audit to service_role;
grant select on table public.duper_admin_reports to service_role;
grant usage, select on sequence public.duper_admin_audit_id_seq to service_role;

create or replace function public.duper_admin_metrics()
returns jsonb
language sql
security definer
set search_path = ''
as $$
  select pg_catalog.jsonb_build_object(
    'database_bytes', pg_catalog.pg_database_size(pg_catalog.current_database()),
    'active_connections', (
      select pg_catalog.count(*)::bigint
      from pg_catalog.pg_stat_activity
      where datname = pg_catalog.current_database()
        and backend_type = 'client backend'
    ),
    'max_connections', pg_catalog.current_setting('max_connections')::integer,
    'storage_file_count', (
      select pg_catalog.count(*)::bigint from public.st_files
    ),
    'storage_file_bytes', (
      select coalesce(pg_catalog.sum(size), 0)::bigint from public.st_files
    ),
    'bucket_object_count', (
      select pg_catalog.count(*)::bigint
      from storage.objects
      where bucket_id = 'duper-files'
    ),
    'bucket_object_bytes', (
      select coalesce(
        pg_catalog.sum(
          case
            when (metadata->>'size') ~ '^[0-9]+$' then (metadata->>'size')::bigint
            else 0
          end
        ), 0
      )::bigint
      from storage.objects
      where bucket_id = 'duper-files'
    ),
    'table_rows_estimate', (
      select coalesce(
        pg_catalog.jsonb_object_agg(relname, n_live_tup), '{}'::jsonb
      )
      from pg_catalog.pg_stat_user_tables
      where schemaname = 'public'
    )
  );
$$;

revoke all on function public.duper_admin_metrics() from public, anon, authenticated;
grant execute on function public.duper_admin_metrics() to service_role;

commit;

-- BOOTSTRAP THE FIRST OWNER AFTER RUNNING THIS SCRIPT.
-- Replace the email with the existing Supabase Auth email of the owner.
-- Do not create a public sign-up page or expose this table to browser roles.
--
-- insert into public.duper_admin_owners (auth_user_id, note)
-- select id, 'Duper primary owner'
-- from auth.users
-- where lower(email) = lower('OWNER_EMAIL_HERE')
-- on conflict (auth_user_id) do update set is_active = true;
