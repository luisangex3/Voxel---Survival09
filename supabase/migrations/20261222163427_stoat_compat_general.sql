alter table public.st_servers alter column owner_id drop not null;
alter table public.st_messages add column nonce text;
insert into public.st_servers(id, owner_id, name) values ('01DUPERSERVER0000000000000', null, 'Duper');
insert into public.st_channels(id, server_id, name) values ('01DUPERGENERAL000000000000', '01DUPERSERVER0000000000000', 'general');
