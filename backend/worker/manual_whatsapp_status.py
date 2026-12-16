"""Preview and publish a fresh, owned dashboard offer using Status admission."""

import asyncio
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from hmac import compare_digest

import httpx

from backend.app.core.db.sync import connect
from backend.app.core.delivery_dedup import has_recent_delivery
from backend.app.core.delivery_errors import REASONS
from backend.app.core.whatsapp import WahaClient
from backend.app.schemas.whatsapp_status import STATUS_CHAT, StatusSettings
from backend.worker.poster import BotPosterError
from backend.worker.status_image_edits import offer_card, ImageEditError
from backend.worker.status_image import safe_image_url, web_url
from backend.worker.whatsapp_delivery import connection_scope, load_policy, lock_account
from backend.worker.whatsapp_status import (
    SEND_BUDGET,
    _feed,
    _insert_status_delivery,
    _now,
    _recent,
    _record_status_attempt,
    _status_expiry,
    _status_slot,
    schedule_open,
    send_reserved,
)


class StatusPublicationError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class StatusSource:
    source_at: datetime
    expires_at: datetime
    key: str
    offer: dict
    media: bytes | None


@dataclass(frozen=True)
class StatusPreview:
    source: StatusSource
    feed: StatusSettings
    account: str
    primary: bool
    card: bytes

    def fingerprint(self, user_id, delivery_id):
        # Bind confirmation to the selected record, exact bytes, link and audience.
        metadata = f"{user_id}\0{delivery_id}\0{self.account}\0{self.feed.model_dump_json()}\0{self.source.offer['affiliate_url']}"
        return sha256(metadata.encode() + b"\0" + self.card).hexdigest()


def _source(conn, user_id, delivery_id, now):
    row = conn.execute(
        """SELECT COALESCE(d.source_at,d.created_at),d.expires_at,d.dedup_key,
                  d.title,d.price,d.coupon,d.category,d.platform,d.affiliate_url,d.source_group_url,
                  d.image_url,t.body,c.image,c.offer->>'image_url'
        FROM promotion_deliveries d
        LEFT JOIN LATERAL (
            SELECT t.body FROM storefront_thumbnails t
            JOIN promotion_deliveries sibling ON sibling.id=t.delivery_id
            WHERE sibling.user_id=d.user_id AND sibling.dedup_key=d.dedup_key
              AND COALESCE(sibling.source_at,sibling.created_at)=COALESCE(d.source_at,d.created_at)
              AND t.expires_at>%s
            ORDER BY (sibling.id=d.id) DESC,sibling.id LIMIT 1
        ) t ON true
        LEFT JOIN LATERAL (
            SELECT c.image,c.offer FROM whatsapp_status_candidates c
            WHERE c.user_id=d.user_id AND c.dedup_key=d.dedup_key
              AND c.source_at=d.source_at AND c.expires_at>%s
            ORDER BY c.id LIMIT 1
        ) c ON true
        WHERE d.user_id=%s AND d.id=%s AND d.chat_id<>%s AND NOT d.manual""",
        (now, now, user_id, delivery_id, STATUS_CHAT),
    ).fetchone()
    if not row:
        raise StatusPublicationError(404, "Oferta não encontrada.")
    (
        source,
        expiry,
        key,
        title,
        price,
        coupon,
        category,
        platform,
        url,
        group,
        image_url,
        thumb,
        candidate,
        candidate_url,
    ) = row
    if (
        not key
        or not title
        or not (price or "").strip()
        or not web_url(url)
        or category == "coupon"
    ):
        raise StatusPublicationError(
            422, "A oferta precisa ter produto, preço e link de afiliado."
        )
    return StatusSource(
        source,
        expiry,
        key,
        dict(
            title=title,
            price=price,
            coupon=coupon,
            category=category,
            platform=platform,
            affiliate_url=url,
            source_group_url=group,
            image_url=next(
                (
                    value
                    for value in (image_url, candidate_url)
                    if safe_image_url(value)
                ),
                None,
            ),
        ),
        candidate or thumb,
    )


def _load_owner_settings(conn, user_id, *, locked=False):
    feed = _feed(conn, user_id, locked=locked, automatic=False)
    account = (
        conn.execute(
            "SELECT name,is_default FROM whatsapp_connections WHERE user_id=%s AND id=%s",
            (user_id, feed.connection_id),
        ).fetchone()
        if feed and feed.connection_id
        else None
    )
    if not account or not feed.contacts:
        raise StatusPublicationError(
            409, "Salve uma conta e uma audiência nas configurações de Status."
        )
    return feed, *account


def _check_freshness(source, policy, now):
    expiry = _status_expiry(policy, source.source_at, source.expires_at)
    if expiry <= now + SEND_BUDGET:
        raise StatusPublicationError(
            409, "A oferta expirou ou não tem tempo suficiente para publicação."
        )
    return expiry


def _load_preview(user_id, delivery_id):
    with connect() as conn:
        now = _now()
        source = _source(conn, user_id, delivery_id, now)
        feed, account, primary = _load_owner_settings(conn, user_id)
        _check_freshness(source, load_policy(conn, user_id, feed.connection_id), now)
    return source, feed, account, primary


async def preview_status(user_id, delivery_id, *, generate=True):
    """Render an owned, still-fresh offer without reserving or contacting WAHA."""
    source, feed, account, primary = await asyncio.to_thread(
        _load_preview, user_id, delivery_id
    )

    def check(conn, now):
        if _source(conn, user_id, delivery_id, now) != source or _load_owner_settings(
            conn, user_id
        ) != (feed, account, primary):
            raise StatusPublicationError(409, "Oferta ou conta alterada.")
        return _check_freshness(
            source, load_policy(conn, user_id, feed.connection_id), now
        )

    scope = f"{source.key}:{source.source_at.isoformat()}:{source.offer['title']}:{source.offer['price']}:{source.offer['coupon']}"
    try:
        card = await offer_card(
            user_id, scope, source.offer, source.media, check, charge_allowed=generate
        )
    except ImageEditError as exc:
        raise StatusPublicationError(exc.status_code, str(exc)) from exc
    return StatusPreview(source, feed, account, primary, card)


def reserve_manual_status(user_id, delivery_id, preview):
    """Revalidate preview and serialize with automatic Status and account sends."""
    with connect() as conn:
        conn.execute("SELECT id FROM users WHERE id=%s FOR UPDATE", (user_id,))
        feed, account, primary = _load_owner_settings(conn, user_id, locked=True)
        if (feed, account, primary) != (preview.feed, preview.account, preview.primary):
            raise StatusPublicationError(
                409, "Configurações de Status alteradas. Gere outra prévia."
            )
        scope, primary = connection_scope(conn, user_id, feed.connection_id)
        lock_account(conn, user_id, scope)
        now = _now()
        source = _source(conn, user_id, delivery_id, now)
        if source != preview.source:
            raise StatusPublicationError(409, "Oferta alterada. Gere outra prévia.")
        policy = load_policy(conn, user_id, scope)
        expiry = _check_freshness(source, policy, now)
        identity = sha256(
            f"manual-status\0{user_id}\0{source.key}\0{source.source_at.isoformat()}".encode()
        ).hexdigest()
        if conn.execute(
            "SELECT 1 FROM promotion_deliveries WHERE id=%s", (identity,)
        ).fetchone() or has_recent_delivery(
            conn, user_id, STATUS_CHAT, source.key, now
        ):
            raise StatusPublicationError(
                409, "Já existe uma publicação desta oferta no Status."
            )
        slot, reason = _status_slot(conn, user_id, scope, primary, policy, now)
        if slot > now:
            raise StatusPublicationError(
                409,
                REASONS.get(
                    reason, "Os envios do WhatsApp estão temporariamente indisponíveis."
                ),
            )
        if not schedule_open(
            now, policy, feed.daily_limit, _recent(conn, user_id, now)
        ):
            raise StatusPublicationError(
                409, "Aguarde o intervalo ou o próximo dia de publicação do Status."
            )
        _insert_status_delivery(
            conn,
            user_id,
            scope,
            identity,
            source.key,
            source.source_at,
            expiry,
            now,
            source.offer,
            manual=True,
        )
        _record_status_attempt(conn, user_id, scope, policy, now)
        return identity, expiry


async def publish_manual_status(user_id, delivery_id, fingerprint):
    """Make at most one write after explicit confirmation; never queue a retry."""
    preview = await preview_status(user_id, delivery_id, generate=False)
    if not compare_digest(fingerprint, preview.fingerprint(user_id, delivery_id)):
        raise StatusPublicationError(
            409,
            "A prévia não corresponde à oferta ou audiência atual. Gere outra prévia.",
        )
    feed = preview.feed
    client = WahaClient(user_id, None if preview.primary else feed.connection_id)
    try:
        available = await client.status_images_available()
    except (BotPosterError, httpx.HTTPError):
        available = False
    if not available:
        raise StatusPublicationError(
            409, "Status exige uma conta conectada ao WAHA NOWEB compatível."
        )
    identity, expiry = await asyncio.to_thread(
        reserve_manual_status, user_id, delivery_id, preview
    )
    state, reason = await send_reserved(
        client,
        feed,
        identity,
        preview.card,
        preview.source.offer["affiliate_url"],
        expiry,
        1,
        user_id,
        retry=False,
    )
    return {"id": identity, "status": state, "reason": REASONS.get(reason)}
