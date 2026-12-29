create or replace function public.duper_new_user() returns trigger language plpgsql security definer set search_path = '' as $$
declare n text := new.raw_user_meta_data->>'username';
begin
  if n is null then
    n := left(coalesce(nullif(trim(new.raw_user_meta_data->>'full_name'), ''), 'usuario'), 20)
         || '_' || left(replace(new.id::text, '-', ''), 8);
  end if;
  insert into public.duper_users values (new.id, n);
  return new;
end $$;
insert into public.duper_users
select id, coalesce(raw_user_meta_data->>'username', 'usuario_' || left(replace(id::text, '-', ''), 8))
from auth.users on conflict do nothing;
