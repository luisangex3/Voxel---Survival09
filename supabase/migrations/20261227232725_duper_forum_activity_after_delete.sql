-- Keep forum thread cards accurate when the latest reply is deleted.
-- Search-path is pinned on both trigger functions to avoid mutable-search-path warnings.
CREATE OR REPLACE FUNCTION public.duper_update_forum_post_activity()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public
AS $$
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
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public
AS $$
DECLARE
  forum_parent_id text;
BEGIN
  UPDATE public.st_channels AS child
  SET message_count = GREATEST(child.message_count - 1, 0),
      last_message_id = (
        SELECT message.id
        FROM public.st_messages AS message
        WHERE message.channel_id = OLD.channel_id
        ORDER BY message.created_at DESC, message.id DESC
        LIMIT 1
      ),
      last_activity_at = COALESCE((
        SELECT message.created_at
        FROM public.st_messages AS message
        WHERE message.channel_id = OLD.channel_id
        ORDER BY message.created_at DESC, message.id DESC
        LIMIT 1
      ), child.created_at)
  WHERE child.id = OLD.channel_id
    AND child.parent_id IS NOT NULL
  RETURNING child.parent_id INTO forum_parent_id;

  IF forum_parent_id IS NOT NULL THEN
    UPDATE public.st_channels AS forum
    SET last_message_id = (
          SELECT post.last_message_id
          FROM public.st_channels AS post
          WHERE post.parent_id = forum_parent_id
          ORDER BY post.last_activity_at DESC NULLS LAST, post.id DESC
          LIMIT 1
        ),
        last_activity_at = COALESCE((
          SELECT MAX(post.last_activity_at)
          FROM public.st_channels AS post
          WHERE post.parent_id = forum_parent_id
        ), forum.created_at)
    WHERE forum.id = forum_parent_id
      AND forum.channel_type = 'ForumChannel';
  END IF;

  RETURN OLD;
END;
$$;
