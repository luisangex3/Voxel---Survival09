-- Restrict legacy prototype tables to each authenticated account.
-- The current Duper client uses the Stoat-compatible Edge API; these tables
-- are retained for backwards compatibility and are not used by current code.

drop policy if exists ver_mensajes on public.duper_messages;
create policy ver_mensajes_propios
  on public.duper_messages
  for select
  to authenticated
  using (user_id = (select auth.uid()));

drop policy if exists ver_usuarios on public.duper_users;
create policy ver_usuarios_propio
  on public.duper_users
  for select
  to authenticated
  using (id = (select auth.uid()));
