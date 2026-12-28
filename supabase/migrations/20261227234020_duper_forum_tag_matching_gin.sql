CREATE INDEX IF NOT EXISTS st_channels_forum_tag_ids_gin_idx
ON public.st_channels
USING GIN (forum_tag_ids jsonb_path_ops)
WHERE parent_id IS NOT NULL;
