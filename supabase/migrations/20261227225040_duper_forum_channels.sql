-- Duper forum channels: parent/child thread channels, tags, archive state and activity.
ALTER TABLE public.st_channels
  ADD COLUMN IF NOT EXISTS forum_pinned boolean NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS forum_pinned_at timestamptz,
  ADD COLUMN IF NOT EXISTS parent_id text,
  ADD COLUMN IF NOT EXISTS forum_tags jsonb NOT NULL DEFAULT '[]'::jsonb,
  ADD COLUMN IF NOT EXISTS forum_tag_ids jsonb NOT NULL DEFAULT '[]'::jsonb,
  ADD COLUMN IF NOT EXISTS forum_guidelines text,
  ADD COLUMN IF NOT EXISTS forum_require_tag boolean NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS forum_layout text NOT NULL DEFAULT 'list',
  ADD COLUMN IF NOT EXISTS forum_sort_order text NOT NULL DEFAULT 'activity',
  ADD COLUMN IF NOT EXISTS forum_auto_archive_minutes integer NOT NULL DEFAULT 4320,
  ADD COLUMN IF NOT EXISTS default_reaction_emoji text,
  ADD COLUMN IF NOT EXISTS archived boolean NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS locked boolean NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS archived_at timestamptz,
  ADD COLUMN IF NOT EXISTS starter_message_id text,
  ADD COLUMN IF NOT EXISTS message_count bigint NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS last_activity_at timestamptz NOT NULL DEFAULT now();

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='public.st_channels'::regclass AND conname='st_channels_parent_id_fkey') THEN
    ALTER TABLE public.st_channels ADD CONSTRAINT st_channels_parent_id_fkey
      FOREIGN KEY (parent_id) REFERENCES public.st_channels(id) ON DELETE CASCADE;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='public.st_channels'::regclass AND conname='st_channels_forum_layout_check') THEN
    ALTER TABLE public.st_channels ADD CONSTRAINT st_channels_forum_layout_check CHECK (forum_layout IN ('list','gallery'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='public.st_channels'::regclass AND conname='st_channels_forum_sort_check') THEN
    ALTER TABLE public.st_channels ADD CONSTRAINT st_channels_forum_sort_check CHECK (forum_sort_order IN ('activity','created'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='public.st_channels'::regclass AND conname='st_channels_forum_archive_check') THEN
    ALTER TABLE public.st_channels ADD CONSTRAINT st_channels_forum_archive_check CHECK (forum_auto_archive_minutes IN (60,1440,4320,10080));
  END IF;
END
$$;

CREATE INDEX IF NOT EXISTS st_channels_parent_activity_idx
  ON public.st_channels (parent_id, last_activity_at DESC, id DESC) WHERE parent_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS st_channels_parent_created_idx
  ON public.st_channels (parent_id, created_at DESC, id DESC) WHERE parent_id IS NOT NULL;

-- Discord forum channels may have multiple independently pinned posts.
-- Replace the old one-pin-per-forum uniqueness restriction with a lookup index.
DROP INDEX IF EXISTS public.st_channels_one_pinned_forum_post_idx;
CREATE INDEX IF NOT EXISTS st_channels_pinned_forum_posts_idx
  ON public.st_channels(parent_id, forum_pinned_at DESC)
  WHERE parent_id IS NOT NULL AND forum_pinned = true;

CREATE OR REPLACE FUNCTION public.duper_update_forum_post_activity()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  forum_parent_id text;
BEGIN
  UPDATE public.st_channels
  SET last_message_id = NEW.id,
      last_activity_at = NEW.created_at,
      message_count = message_count + 1,
      archived = false,
      archived_at = NULL
  WHERE id = NEW.channel_id
    AND parent_id IS NOT NULL
  RETURNING parent_id INTO forum_parent_id;

  IF forum_parent_id IS NOT NULL THEN
    UPDATE public.st_channels
    SET last_message_id = NEW.id,
        last_activity_at = NEW.created_at
    WHERE id = forum_parent_id
      AND channel_type = 'ForumChannel';
  END IF;

  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION public.duper_decrement_forum_post_activity()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  UPDATE public.st_channels
  SET message_count = GREATEST(message_count - 1, 0)
  WHERE id = OLD.channel_id AND parent_id IS NOT NULL;
  RETURN OLD;
END;
$$;

DROP TRIGGER IF EXISTS duper_forum_post_message_insert ON public.st_messages;
CREATE TRIGGER duper_forum_post_message_insert AFTER INSERT ON public.st_messages
FOR EACH ROW EXECUTE FUNCTION public.duper_update_forum_post_activity();

DROP TRIGGER IF EXISTS duper_forum_post_message_delete ON public.st_messages;
CREATE TRIGGER duper_forum_post_message_delete AFTER DELETE ON public.st_messages
FOR EACH ROW EXECUTE FUNCTION public.duper_decrement_forum_post_activity();

REVOKE ALL ON FUNCTION public.duper_update_forum_post_activity() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.duper_decrement_forum_post_activity() FROM PUBLIC, anon, authenticated;
