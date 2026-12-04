"""The automatic delivery deduplication rule, shared with the preview."""

from datetime import timedelta


def has_recent_delivery(conn, user_id, chat_id, key, now, exclude_id=""):
    """Check the delivery dedup window without counting audit-only discards."""
    return bool(
        conn.execute(
            """SELECT id FROM promotion_deliveries WHERE user_id=%s AND chat_id=%s
            AND dedup_key=%s AND created_at>=%s AND ((status IN ('queued','retrying') AND expires_at>%s)
            OR status IN ('sending','sent','uncertain')
            OR (status='cancelled' AND reason='burst_superseded')) AND id<>%s LIMIT 1""",
            (user_id, chat_id, key, now - timedelta(minutes=30), now, exclude_id),
        ).fetchone()
    )
