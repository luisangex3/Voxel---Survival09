update public.st_servers
set discovery_category = 'community'
where discovery_category is null;

alter table public.st_servers
  alter column discovery_category set default 'community',
  alter column discovery_category set not null;
