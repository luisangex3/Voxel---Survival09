REVOKE EXECUTE ON FUNCTION public.rls_auto_enable() FROM PUBLIC, anon, authenticated;
REVOKE EXECUTE ON FUNCTION public.st_sync_server_member_count() FROM PUBLIC, anon, authenticated;
ALTER FUNCTION public.st_sync_server_member_count() SET search_path = pg_catalog;
