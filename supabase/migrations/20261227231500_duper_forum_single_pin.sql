-- Match Discord's current Forum Channels behavior: one pinned post per forum.
-- Pinning a different post replaces the previous pin in that same forum.
CREATE UNIQUE INDEX IF NOT EXISTS st_channels_one_pinned_forum_post_idx
    ON public.st_channels(parent_id)
    WHERE parent_id IS NOT NULL AND forum_pinned = true;
