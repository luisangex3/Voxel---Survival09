CREATE OR REPLACE FUNCTION public.claim_duper_maintenance()
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO ''
AS $function$
declare
  v_state app_private.duper_maintenance_state%rowtype;
begin
  select * into v_state
  from app_private.duper_maintenance_state
  where id = true
  for update;

  if v_state.last_success_at is not null
     and v_state.last_success_at > now() - interval '20 hours' then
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
$function$;
