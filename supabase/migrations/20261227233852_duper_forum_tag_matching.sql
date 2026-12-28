ALTER TABLE public.st_channels
  ADD COLUMN IF NOT EXISTS forum_tag_setting text NOT NULL DEFAULT 'match_some';

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_constraint
    WHERE conrelid = 'public.st_channels'::regclass
      AND conname = 'st_channels_forum_tag_setting_check'
  ) THEN
    ALTER TABLE public.st_channels
      ADD CONSTRAINT st_channels_forum_tag_setting_check
      CHECK (forum_tag_setting IN ('match_some', 'match_all'));
  END IF;
END
$$;
