-- Retention must never remove private DMs or group conversations.
-- Only unpinned messages in server text channels older than the configured
-- cutoff are eligible. Active polls are preserved until closed or expired.

CREATE OR REPLACE FUNCTION public.get_duper_expired_server_message_ids(
  p_before timestamptz,
  p_limit integer DEFAULT 500
)
RETURNS TABLE(id text)
LANGUAGE sql
SECURITY DEFINER
SET search_path = ''
AS $function$
  SELECT m.id
  FROM public.st_messages AS m
  INNER JOIN public.st_channels AS c
    ON c.id = m.channel_id
  WHERE m.created_at < p_before
    AND m.pinned IS FALSE
    AND c.server_id IS NOT NULL
    AND c.channel_type = 'TextChannel'
    AND NOT EXISTS (
      SELECT 1
      FROM public.st_polls AS p
      WHERE p.message_id = m.id
        AND p.closed_at IS NULL
        AND (p.expires_at IS NULL OR p.expires_at > now())
    )
  ORDER BY m.created_at ASC
  LIMIT LEAST(GREATEST(COALESCE(p_limit, 500), 1), 500);
$function$;

REVOKE EXECUTE ON FUNCTION public.get_duper_expired_server_message_ids(timestamptz, integer)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.get_duper_expired_server_message_ids(timestamptz, integer)
  TO service_role;
