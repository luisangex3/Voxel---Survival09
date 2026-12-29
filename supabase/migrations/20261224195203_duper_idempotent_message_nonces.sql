CREATE UNIQUE INDEX IF NOT EXISTS st_messages_channel_author_nonce_uidx
ON public.st_messages (channel_id, author_id, nonce)
WHERE nonce IS NOT NULL AND nonce <> '';
