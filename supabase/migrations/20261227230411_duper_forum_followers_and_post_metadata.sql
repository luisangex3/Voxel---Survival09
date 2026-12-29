-- Discord-style forum follows: users can follow individual posts and receive
-- push notifications when someone replies to that discussion.
CREATE TABLE IF NOT EXISTS public.st_forum_post_followers (
    channel_id text NOT NULL REFERENCES public.st_channels(id) ON DELETE CASCADE,
    user_id text NOT NULL REFERENCES public.st_users(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (channel_id, user_id)
);

CREATE INDEX IF NOT EXISTS st_forum_post_followers_user_idx
    ON public.st_forum_post_followers(user_id, created_at DESC);

ALTER TABLE public.st_forum_post_followers ENABLE ROW LEVEL SECURITY;
GRANT SELECT, INSERT, DELETE ON public.st_forum_post_followers TO service_role;
