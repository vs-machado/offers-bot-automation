"""Select fresh offers and reserve writes using the shared WhatsApp pacing policy."""

import asyncio
import base64
from datetime import datetime, time, timedelta, timezone
import hashlib
import logging
from pathlib import Path
import secrets
from zoneinfo import ZoneInfo

import httpx
from psycopg.types.json import Jsonb

from backend.app.core.db.sync import connect
from backend.app.core.delivery_dedup import has_recent_delivery
from backend.app.core.delivery_errors import classify_failure
from backend.app.core.gaming_policy import (
    accepts_gaming,
    load_gaming_policy,
)
from backend.app.core.offer_categories import accepts_category
from backend.app.core.shopee_debug import debug_mode_enabled
from backend.app.core.shopee_source import SOURCE_ID as SHOPEE_SOURCE_ID
from backend.app.core.whatsapp import WahaClient
from backend.app.core.whatsapp_source import allows_automatic_delivery
from backend.app.schemas.whatsapp_policy import promotion_ttl
from backend.app.schemas.whatsapp_status import STATUS_CHAT, StatusSettings
from backend.worker.status_image_edits import offer_card, ImageEditError, purge_edits
from backend.worker.poster import BotPosterError
from backend.worker.status_image import (
    safe_image_url,
    web_url,
)
from backend.worker.storefront_media import MAX_INPUT, thumbnail
from backend.worker.whatsapp_delivery import (
    connection_scope,
    current_send_slot,
    load_policy,
    lock_account,
    offer_key,
    record_outcome,
)

LOGGER = logging.getLogger(__name__)
SEND_BUDGET = timedelta(seconds=25)
POLL_SECONDS = 15


def _now():
    return datetime.now(timezone.utc)


def _feed(conn, user_id, *, locked=False, automatic=True):
    row = conn.execute(
        "SELECT connection_id,settings,enabled FROM whatsapp_status_feeds WHERE user_id=%s"
        + (" AND enabled" if automatic else "")
        + (" FOR UPDATE" if locked else ""),
        (user_id,),
    ).fetchone()
    return (
        StatusSettings(**row[1], enabled=row[2], connection_id=row[0]) if row else None
    )


def _eligible(conn, user_id, settings, offer):
    return (
        offer["category"] != "coupon"
        and accepts_category(settings.categories, offer["category"])
        and (not settings.coupon_only or bool(offer["coupon"]))
        and (
            offer["source_group_url"] != SHOPEE_SOURCE_ID
            or not debug_mode_enabled(conn, user_id)
        )
        and allows_automatic_delivery(
            conn, user_id, offer["source_group_url"], STATUS_CHAT
        )
        and (
            not offer["is_gaming"]
            or accepts_gaming(
                load_gaming_policy(conn, user_id),
                user_id,
                "whatsapp",
                STATUS_CHAT,
                offer["product_key"],
            )
        )
    )


def capture_candidate(
    user_id: int,
    context: dict,
    text: str,
    source_stamp: float | None,
    source_image: str | None,
    provider_image: str | None,
):
    """Capture tenant-owned offer/media only while opted in; keep five newest unique candidates."""
    title = (context.get("title") or "").strip()
    price = (context.get("advertised_price") or "").strip()
    url = context.get("affiliate_url")
    product = context.get("product_key")
    if not title or not price or not product or not web_url(url) or len(url) > 1000:
        return
    now = _now()
    source = (
        min(now, datetime.fromtimestamp(source_stamp, timezone.utc))
        if source_stamp is not None
        else now
    )
    if source + timedelta(seconds=promotion_ttl()) <= now + SEND_BUDGET:
        return
    media = None
    # Telegram and WhatsApp readers can pass a local image; provider URLs never are local.
    if (
        source_image
        and context.get("source_group_url") != SHOPEE_SOURCE_ID
        and "://" not in source_image
    ):
        try:
            with Path(source_image).open("rb") as file:
                data = file.read(MAX_INPUT + 1)
            if len(data) <= MAX_INPUT:
                media = thumbnail(base64.b64encode(data).decode("ascii"))
        except OSError:
            pass
    image_url = next(
        (value for value in (provider_image, source_image) if safe_image_url(value)),
        None,
    )
    if media is None and image_url is None:
        return
    offer = {
        "title": title[:200],
        "price": price[:200],
        "affiliate_url": url,
        "coupon": (context.get("coupon") or "").strip()[:200] or None,
        "category": context.get("category", "other"),
        "platform": context.get("platform"),
        "source_group_url": context.get("source_group_url"),
        "image_url": image_url,
        "product_key": product,
        "is_gaming": bool(context.get("is_gaming")),
    }
    key = offer_key(context, text)
    identity = hashlib.sha256(
        f"status\0{user_id}\0{context.get('identity')}\0{key}".encode()
    ).hexdigest()
    with connect() as conn:
        feed = _feed(conn, user_id, locked=True)
        if not feed or not _eligible(conn, user_id, feed, offer):
            return
        policy = load_policy(conn, user_id, feed.connection_id)
        expiry = source + timedelta(seconds=min(policy.ttl_seconds, promotion_ttl()))
        now = _now()
        if expiry <= now + SEND_BUDGET or has_recent_delivery(
            conn, user_id, STATUS_CHAT, key, now
        ):
            return
        # Preserve the newer source among duplicate candidates. Never renew a reserved ID.
        conn.execute(
            """DELETE FROM whatsapp_status_candidates c WHERE user_id=%s
            AND (expires_at<=%s OR (dedup_key=%s AND source_at<%s AND NOT EXISTS
                (SELECT 1 FROM promotion_deliveries d WHERE d.id=c.id)))""",
            (user_id, now, key, source),
        )
        conn.execute(
            """INSERT INTO whatsapp_status_candidates
            (id,user_id,source_at,expires_at,dedup_key,offer,image)
            SELECT %s,%s,%s,%s,%s,%s,%s
            WHERE NOT EXISTS (SELECT 1 FROM whatsapp_status_candidates WHERE user_id=%s AND dedup_key=%s)
            AND NOT EXISTS (SELECT 1 FROM promotion_deliveries WHERE id=%s)
            ON CONFLICT DO NOTHING""",
            (
                identity,
                user_id,
                source,
                expiry,
                key,
                Jsonb(offer),
                media,
                user_id,
                key,
                identity,
            ),
        )
        conn.execute(
            """DELETE FROM whatsapp_status_candidates WHERE id IN (
            SELECT c.id FROM whatsapp_status_candidates c WHERE c.user_id=%s
              AND NOT EXISTS (SELECT 1 FROM promotion_deliveries d WHERE d.id=c.id)
            ORDER BY c.source_at DESC,c.id DESC OFFSET 5)""",
            (user_id,),
        )


def schedule_open(now, policy, limit, recent):
    """Use the account timezone/window and evenly pace distinct attempts; no catch-up."""
    zone = ZoneInfo(policy.posting_timezone)
    local = now.astimezone(zone)
    midnight = datetime.combine(local.date(), time.min, zone)
    if not policy.start_hour_utc <= local.hour < policy.end_hour_utc:
        return False
    spacing = timedelta(hours=(policy.end_hour_utc - policy.start_hour_utc) / limit)
    return sum(at >= midnight for at in recent) < limit and all(
        at <= now - spacing for at in recent
    )


def _recent(conn, user_id, now):
    return [
        row[0]
        for row in conn.execute(
            """SELECT created_at FROM promotion_deliveries
        WHERE user_id=%s AND chat_id=%s AND created_at>%s""",
            (user_id, STATUS_CHAT, now - timedelta(days=2)),
        ).fetchall()
    ]


def _status_slot(conn, user_id, scope, primary, policy, now):
    return current_send_slot(
        conn, user_id, STATUS_CHAT, scope, primary, "status", policy, now, now
    )


def _status_expiry(policy, source, expiry):
    return min(
        expiry, source + timedelta(seconds=min(policy.ttl_seconds, promotion_ttl()))
    )


def _insert_status_delivery(
    conn, user_id, scope, identity, key, source, expiry, now, offer, *, manual=False
):
    conn.execute(
        """INSERT INTO promotion_deliveries
        (id,user_id,chat_id,title,price,coupon,category,platform,affiliate_url,source_group_url,
         status,stage,source_at,dedup_key,expires_at,connection_id,attempts,created_at,updated_at,manual)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'sending','posting',%s,%s,%s,%s,1,%s,%s,%s)""",
        (
            identity,
            user_id,
            STATUS_CHAT,
            offer["title"],
            offer["price"],
            offer["coupon"],
            offer["category"],
            offer["platform"],
            offer["affiliate_url"],
            offer["source_group_url"],
            source,
            key,
            expiry,
            scope,
            now,
            now,
            manual,
        ),
    )


def _record_status_attempt(conn, user_id, scope, policy, now):
    minimum = policy.account_interval_seconds
    maximum = policy.account_interval_max_seconds or minimum
    gap = minimum + secrets.randbelow(maximum - minimum + 1)
    conn.execute(
        """INSERT INTO whatsapp_send_attempts (user_id,chat_id,attempted_at,connection_id,next_send_at)
        VALUES (%s,%s,%s,%s,%s)""",
        (user_id, STATUS_CHAT, now, scope, now + timedelta(seconds=gap)),
    )
    conn.execute(
        "DELETE FROM whatsapp_send_attempts WHERE user_id=%s AND attempted_at<%s",
        (user_id, now - timedelta(days=2)),
    )


def _options(user_id):
    with connect() as conn:
        feed = _feed(conn, user_id)
        if not feed:
            return None, []
        now = _now()
        scope, primary = connection_scope(conn, user_id, feed.connection_id)
        policy = load_policy(conn, user_id, scope)
        slot, _ = _status_slot(conn, user_id, scope, primary, policy, now)
        if slot > now:
            return None, []
        is_due = schedule_open(
            now, policy, feed.daily_limit, _recent(conn, user_id, now)
        )
        rows = conn.execute(
            """SELECT c.id,c.offer,c.image FROM whatsapp_status_candidates c
            LEFT JOIN promotion_deliveries d ON d.id=c.id
            WHERE c.user_id=%s AND c.expires_at>%s AND ((%s AND d.id IS NULL) OR d.status='retrying')
            ORDER BY (d.id IS NOT NULL) DESC, c.source_at DESC,c.id DESC LIMIT 6""",
            (user_id, now + SEND_BUDGET, is_due),
        ).fetchall()
        return feed, rows


def reserve(user_id, feed, identity):
    """Recheck opt-in, freshness, dedup and all pacing under owner/account locks before POST."""
    with connect() as conn:
        conn.execute("SELECT id FROM users WHERE id=%s FOR UPDATE", (user_id,))
        if _feed(conn, user_id, locked=True) != feed:
            return None
        scope, primary = connection_scope(conn, user_id, feed.connection_id)
        lock_account(conn, user_id, scope)
        row = conn.execute(
            """SELECT c.source_at,c.expires_at,c.dedup_key,c.offer,
            d.status,d.attempts,d.updated_at,d.connection_id FROM whatsapp_status_candidates c
            LEFT JOIN promotion_deliveries d ON d.id=c.id WHERE c.id=%s AND c.user_id=%s""",
            (identity, user_id),
        ).fetchone()
        if not row:
            return None
        source, expiry, key, offer, state, attempts, updated, previous_scope = row
        now = _now()
        policy = load_policy(conn, user_id, scope)
        expiry = _status_expiry(policy, source, expiry)
        if expiry <= now + SEND_BUDGET or not _eligible(conn, user_id, feed, offer):
            return None
        slot, _ = _status_slot(conn, user_id, scope, primary, policy, now)
        if slot > now or has_recent_delivery(
            conn, user_id, STATUS_CHAT, key, now, exclude_id=identity
        ):
            return None
        if state is None:
            if not schedule_open(
                now, policy, feed.daily_limit, _recent(conn, user_id, now)
            ):
                return None
            _insert_status_delivery(
                conn, user_id, scope, identity, key, source, expiry, now, offer
            )
        elif (
            state == "retrying"
            and previous_scope == scope
            and attempts < 3
            and now >= updated + timedelta(seconds=15 * 2 ** (attempts - 1))
        ):
            conn.execute(
                """UPDATE promotion_deliveries SET status='sending',reason=NULL,attempts=attempts+1,
                updated_at=%s,expires_at=%s WHERE id=%s""",
                (now, expiry, identity),
            )
        else:
            return None
        _record_status_attempt(conn, user_id, scope, policy, now)
        return expiry, (attempts or 0) + 1


def _finish(identity, state, reason):
    with connect() as conn:
        conn.execute(
            """UPDATE promotion_deliveries SET status=%s,reason=%s,updated_at=CURRENT_TIMESTAMP
            WHERE id=%s AND status='sending'""",
            (state, reason, identity),
        )
        if state != "retrying":
            conn.execute(
                "DELETE FROM whatsapp_status_candidates WHERE id=%s", (identity,)
            )


async def send_reserved(
    client, feed, identity, image, url, expiry, attempt, user_id, *, retry=True
):
    """Retry only explicit non-delivery within original lifetime; never replay ambiguous writes."""
    if expiry <= _now() + timedelta(seconds=20):
        await asyncio.to_thread(_finish, identity, "expired", "promotion_expired")
        return "expired", "promotion_expired"
    retry_after = None
    try:
        confirmed = await asyncio.wait_for(
            client.send_status_image(image, url, feed.contacts), timeout=20
        )
        state, reason = (
            ("sent", None) if confirmed else ("uncertain", "delivery_uncertain")
        )
    except Exception as exc:
        code = getattr(exc, "status_code", None)
        reason = classify_failure(exc, "posting", "whatsapp")
        retry_after = getattr(exc, "retry_after", None)
        safe = (
            isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout)) or code == 429
        )
        if safe:
            delay = max(
                15 * 2 ** (attempt - 1), retry_after or 0, 60 if code == 429 else 0
            )
            state = (
                "retrying"
                if retry
                and attempt < 3
                and _now() + timedelta(seconds=delay) + SEND_BUDGET < expiry
                else "failed"
            )
        elif code in (400, 401, 403, 404, 405, 422, 501):
            state = "failed"
            if code in (405, 422, 501):
                reason = "whatsapp_destination"
        else:
            state, reason = "uncertain", "delivery_uncertain"
    await asyncio.to_thread(
        record_outcome,
        user_id,
        STATUS_CHAT,
        reason,
        retry_after,
        connection_id=feed.connection_id,
    )
    await asyncio.to_thread(_finish, identity, state, reason)
    LOGGER.info(
        "WhatsApp Status delivery=%s user=%s connection=%s status=%s reason=%s",
        identity,
        user_id,
        feed.connection_id,
        state,
        reason,
    )
    return state, reason


def _active_users():
    with connect() as conn:
        purge_edits(conn)
        conn.execute(
            "DELETE FROM whatsapp_status_candidates WHERE expires_at<=CURRENT_TIMESTAMP"
        )
        return [
            row[0]
            for row in conn.execute("""SELECT f.user_id FROM whatsapp_status_feeds f WHERE f.enabled
            AND EXISTS (SELECT 1 FROM whatsapp_status_candidates c WHERE c.user_id=f.user_id)
            ORDER BY f.user_id""").fetchall()
        ]


def _admit_edit(conn, now, user_id, feed, identity, offer):
    row = conn.execute(
        """SELECT source_at,expires_at,dedup_key,offer FROM whatsapp_status_candidates
        WHERE user_id=%s AND id=%s AND NOT EXISTS (SELECT 1 FROM promotion_deliveries WHERE id=%s)""",
        (user_id, identity, identity),
    ).fetchone()
    if (
        not row
        or row[3] != offer
        or _feed(conn, user_id, locked=True) != feed
        or not _eligible(conn, user_id, feed, offer)
    ):
        raise ImageEditError(409, "Oferta ou configuração alterada.")
    scope, primary = connection_scope(conn, user_id, feed.connection_id)
    policy = load_policy(conn, user_id, scope)
    slot, _ = _status_slot(conn, user_id, scope, primary, policy, now)
    if (
        slot > now
        or has_recent_delivery(conn, user_id, STATUS_CHAT, row[2], now)
        or not schedule_open(now, policy, feed.daily_limit, _recent(conn, user_id, now))
    ):
        raise ImageEditError(409, "Oferta duplicada ou fora do horário.")
    return _status_expiry(policy, row[0], row[1])


async def publish_status_once(user_id):
    """Select the newest renderable offer for this tenant, with one write at most per poll."""
    feed, rows = await asyncio.to_thread(_options, user_id)
    if not rows:
        return
    with connect() as conn:
        _, primary = connection_scope(conn, user_id, feed.connection_id)
    client = WahaClient(user_id, None if primary else feed.connection_id)
    if not await client.status_images_available():
        return
    for identity, offer, local_image in rows:
        try:
            card = await offer_card(
                user_id,
                identity,
                offer,
                local_image,
                lambda conn, now, identity=identity, offer=offer: _admit_edit(
                    conn, now, user_id, feed, identity, offer
                ),
                automatic=True,
            )
        except ImageEditError as exc:
            LOGGER.warning(
                "Status image unavailable for user %s (%s): %s",
                user_id,
                exc.status_code,
                exc,
            )
            if exc.status_code >= 429:
                return
            continue
        claim = await asyncio.to_thread(reserve, user_id, feed, identity)
        if claim:
            expiry, attempt = claim
            await send_reserved(
                client,
                feed,
                identity,
                card,
                offer["affiliate_url"],
                expiry,
                attempt,
                user_id,
            )
            return


async def whatsapp_status_loop():
    """Poll fresh candidates independently of source ingestion and existing posting queues."""

    async def publish(user_id):
        try:
            await publish_status_once(user_id)
        except (BotPosterError, httpx.HTTPError):
            LOGGER.warning("WhatsApp Status preflight unavailable for user %s", user_id)
        except Exception:
            LOGGER.exception("WhatsApp Status iteration failed for user %s", user_id)

    while True:
        try:
            users = await asyncio.to_thread(_active_users)
            for index in range(0, len(users), 8):
                await asyncio.gather(
                    *(publish(user_id) for user_id in users[index : index + 8])
                )
        except Exception:
            LOGGER.exception("Could not scan WhatsApp Status feeds")
        await asyncio.sleep(POLL_SECONDS)
