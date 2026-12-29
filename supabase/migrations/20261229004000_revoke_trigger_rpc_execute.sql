-- st_record_message_event() is only an internal trigger function; clients must not call it as RPC.
revoke all privileges on function public.st_record_message_event() from public, anon, authenticated;
grant execute on function public.st_record_message_event() to service_role;
