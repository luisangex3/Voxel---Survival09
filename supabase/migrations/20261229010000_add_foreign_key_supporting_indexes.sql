-- Restore the migration that is already applied to the connected Duper Supabase project.
-- These indexes support lookups and cascading deletes on frequently-used foreign keys.
create index if not exists st_bans_moderator_id_idx on public.st_bans (moderator_id);
create index if not exists st_bans_user_id_idx on public.st_bans (user_id);
create index if not exists st_emojis_creator_id_idx on public.st_emojis (creator_id);
create index if not exists st_emojis_file_id_idx on public.st_emojis (file_id);
create index if not exists st_invites_channel_id_idx on public.st_invites (channel_id);
create index if not exists st_invites_creator_id_idx on public.st_invites (creator_id);
create index if not exists st_pins_message_id_idx on public.st_pins (message_id);
create index if not exists st_pins_pinned_by_idx on public.st_pins (pinned_by);
create index if not exists st_poll_votes_user_id_idx on public.st_poll_votes (user_id);
create index if not exists st_polls_created_by_idx on public.st_polls (created_by);
create index if not exists st_reactions_user_id_idx on public.st_reactions (user_id);
create index if not exists st_reports_reporter_id_idx on public.st_reports (reporter_id);
create index if not exists st_servers_owner_id_idx on public.st_servers (owner_id);
