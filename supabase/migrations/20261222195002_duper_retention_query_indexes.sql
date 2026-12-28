create index if not exists st_messages_created_at_idx
  on public.st_messages (created_at, id);
create index if not exists st_files_tag_created_at_idx
  on public.st_files (tag, created_at, id);
create index if not exists st_events_created_at_idx
  on public.st_events (created_at, id);
