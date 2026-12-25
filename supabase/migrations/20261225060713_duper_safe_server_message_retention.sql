-- Duper retention safety: delete atomically and retain useful channel history.
-- Only server text channels are eligible. DM/group conversations are excluded.

CREATE INDEX IF NOT EXISTS st_messages_channel_retention_idx
  ON public.st_messages (channel_id, created_at DESC, id DESC);

CREATE OR REPLACE FUNCTION public.duper_prune_old_server_messages(
  p_before timestamptz,
  p_keep_recent integer DEFAULT 100,
  p_batch_size integer DEFAULT 500
)
RETURNS integer
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path TO ''
AS $function$
DECLARE
  v_deleted integer := 0;
  v_keep_recent integer := greatest(0, least(coalesce(p_keep_recent, 100), 10000));
  v_batch_size integer := greatest(1, least(coalesce(p_batch_size, 500), 1000));
BEGIN
  WITH ranked AS MATERIALIZED (
    SELECT
      m.id,
      m.created_at,
      m.pinned,
      m.system,
      row_number() OVER (
        PARTITION BY m.channel_id
        ORDER BY m.created_at DESC, m.id DESC
      ) AS channel_position
    FROM public.st_messages AS m
    INNER JOIN public.st_channels AS c
      ON c.id = m.channel_id
    WHERE c.server_id IS NOT NULL
      AND c.channel_type = 'TextChannel'
  ),
  candidates AS MATERIALIZED (
    SELECT r.id
    FROM ranked AS r
    WHERE r.channel_position > v_keep_recent
      AND r.created_at < p_before
      AND coalesce(r.pinned, false) = false
      AND r.system IS NULL
      AND NOT EXISTS (
        SELECT 1
        FROM public.st_polls AS p
        WHERE p.message_id = r.id
          AND p.closed_at IS NULL
          AND (p.expires_at IS NULL OR p.expires_at > now())
      )
    ORDER BY r.created_at ASC, r.id ASC
    LIMIT v_batch_size
  ),
  deleted AS (
    DELETE FROM public.st_messages AS m
    USING candidates AS d
    WHERE m.id = d.id
    RETURNING m.id
  )
  SELECT count(*)::integer
    INTO v_deleted
  FROM deleted;

  RETURN coalesce(v_deleted, 0);
END;
$function$;

REVOKE ALL ON FUNCTION public.duper_prune_old_server_messages(timestamptz, integer, integer)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.duper_prune_old_server_messages(timestamptz, integer, integer)
  TO service_role;

COMMENT ON FUNCTION public.duper_prune_old_server_messages(timestamptz, integer, integer)
  IS 'Atomically prunes expired messages only in server TextChannel channels; preserves DMs, group DMs, pinned and system messages, active polls, and the newest N messages per channel.';
