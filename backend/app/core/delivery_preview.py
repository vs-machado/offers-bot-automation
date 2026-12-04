"""Read an owned caption and evaluate automatic publishing without reserving a send."""

from datetime import datetime, timedelta, timezone

from backend.app.core.delivery_errors import REASONS
from backend.app.core.gaming_policy import (
    accepts_gaming,
    is_gaming_offer,
    load_gaming_policy,
    normalized_title,
)
from backend.app.core.offer_categories import accepts_category
from backend.app.core.db.sync import connect
from backend.app.core.delivery_dedup import has_recent_delivery
from backend.worker.whatsapp_delivery import (
    connection_scope,
    current_send_slot,
    load_policy,
)


def preview_delivery(user_id: int, identity: str) -> dict | None:
    """Return a point-in-time evaluation; never enqueue, reserve, or call a provider."""
    with connect() as conn:
        row = conn.execute(
            """SELECT chat_id,text,image_url,title,category,dedup_key,source_at,created_at,expires_at,reason,status
            FROM promotion_deliveries WHERE id=%s AND user_id=%s""",
            (identity, user_id),
        ).fetchone()
        if not row:
            return None
        (
            chat,
            text,
            image,
            title,
            category,
            key,
            source,
            created,
            expiry,
            original_reason,
            original_status,
        ) = row

        def result(status, reason=None, next_at=None):
            return {
                "text": text,
                "has_image": bool(image),
                "status": status,
                "reason": REASONS.get(reason),
                "next_at": next_at,
            }

        if not text:
            return result("blocked", original_reason or "preview_unavailable")
        if original_status == "sent":
            return result("blocked", "duplicate_offer")
        if original_status in {"uncertain", "sending"}:
            return result("blocked", "delivery_uncertain")
        if original_reason == "burst_superseded":
            return result("blocked", original_reason)
        now = datetime.now(timezone.utc)
        destination = conn.execute(
            "SELECT platform,chat_type,categories,connection_id FROM destination_channels WHERE user_id=%s AND chat_id=%s AND enabled=true",
            (user_id, chat),
        ).fetchone()
        if not destination:
            return result("blocked", "destination_disabled_or_removed")
        platform, chat_type, categories, account = destination
        if not accepts_category(categories, category or "other"):
            return result("blocked", "category_disabled")
        if is_gaming_offer(title or "") and not accepts_gaming(
            load_gaming_policy(conn, user_id),
            user_id,
            platform,
            chat,
            key or normalized_title(title or ""),
        ):
            return result("blocked", "gaming_reduced")
        if key and has_recent_delivery(
            conn, user_id, chat, key, now, exclude_id=identity
        ):
            return result("blocked", "duplicate_offer")
        if platform == "whatsapp":
            account, primary = connection_scope(conn, user_id, account)
            policy = load_policy(conn, user_id, account)
            expiry = min(
                expiry, (source or created) + timedelta(seconds=policy.ttl_seconds)
            )
        if now + timedelta(seconds=25) >= expiry:
            return result("blocked", "promotion_expired")
        if platform == "whatsapp":
            slot, reason = current_send_slot(
                conn, user_id, chat, account, primary, chat_type, policy, now, created
            )
            if slot + timedelta(seconds=25) >= expiry:
                return result("blocked", reason or "policy_deadline", slot)
            if slot > now:
                return result("waiting", reason, slot)
        return result("eligible")
