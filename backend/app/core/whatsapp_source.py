"""Private WAHA ingestion; diagnostics cannot invoke any delivery code."""

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from backend.app.core.urubu import clean_caption
from backend.app.core.whatsapp import GROUP_ID
from backend.app.core.whatsapp_connections import client_for
from backend.app.models.whatsapp_connection import WhatsAppConnection
from backend.app.models.whatsapp_source import WhatsAppSource, WhatsAppSourceEvent

HISTORY_LIMIT = 50
TELEGRAM_LIMIT = 100
COMPARE_WINDOW = 1800
SESSION = re.compile(r"offers-user-([1-9][0-9]{0,9})(?:-connection-[1-9][0-9]{0,9})?")


def valid_signature(body: bytes, signature: str, secret: str) -> bool:
    """Authenticate the raw webhook body using WAHA's SHA-512 HMAC."""
    return bool(
        secret and re.fullmatch(r"[a-fA-F0-9]{128}", signature)
    ) and hmac.compare_digest(
        hmac.digest(secret.encode(), body, "sha512").hex(), signature.lower()
    )


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def allows_automatic_delivery(
    conn, user_id: int, source: str | None, chat_id: str
) -> bool:
    """Recheck the saved revision and prevent sending back to any opted-in group."""
    if not isinstance(source, str) or not source.startswith("wa:"):
        return True
    group, _, revision = source.removeprefix("wa:").partition(":")
    return bool(
        conn.execute(
            """SELECT 1 FROM whatsapp_sources WHERE user_id=%s AND group_id=%s AND revision=%s AND mode='publish'
            AND NOT EXISTS(SELECT 1 FROM whatsapp_sources WHERE user_id=%s AND group_id=%s)""",
            (user_id, group, revision, user_id, chat_id),
        ).fetchone()
    )


def incoming_message(event: object, now: float):
    """Reject private chats, outgoing messages, stale history and unsupported events."""
    if not isinstance(event, dict) or event.get("event") != "message":
        return None
    session = event.get("session")
    match = SESSION.fullmatch(session) if isinstance(session, str) else None
    message = event.get("payload")
    if not match or not isinstance(message, dict) or message.get("fromMe") is not False:
        return None
    if message.get("source") == "api":
        return None
    group, identity, body, stamp = (
        message.get(key) for key in ("from", "id", "body", "timestamp")
    )
    if not isinstance(group, str) or len(group) > 100 or not GROUP_ID.fullmatch(group):
        return None
    if (
        not isinstance(identity, str)
        or not 0 < len(identity) <= 250
        or not isinstance(body, str)
        or not body.strip()
    ):
        return None
    if type(stamp) not in (int, float) or not now - 600 <= stamp <= now + 15:
        return None
    user_id = int(match[1])
    if user_id > 2147483647:
        return None
    return user_id, session, group, digest(identity), body[:4000], min(stamp, now)


def fingerprints(offer) -> list[str]:
    """Match normalized marketplace identity at the same observed price."""
    # Only worker diagnostics parse offers; the API image does not ship offers_bot.
    from offers_bot.parser import product_match_keys
    from backend.worker.whatsapp_delivery import normalize_price

    prices = [normalize_price(value or "") for value in (offer.price, offer.card_price)]
    return [digest(json.dumps([key, prices])) for key in product_match_keys(offer.url)]


PREVIEW_PREFIX = "data:image/jpeg;base64,"
MAX_PREVIEW_BYTES = 512 * 1024
PREVIEW_REFERENCE_PREFIX = "whatsapp-preview:"


def preview_image(payload: dict) -> str | None:
    """Extract the bounded embedded JPEG from a NOWEB link preview."""
    value = payload.get("_data")
    for key in ("message", "extendedTextMessage", "jpegThumbnail"):
        value = value.get(key) if isinstance(value, dict) else None
    if isinstance(value, dict) and value.get("type") == "Buffer":
        value = value.get("data")
    try:
        if isinstance(value, list) and len(value) <= MAX_PREVIEW_BYTES:
            image = bytes(value)
        elif isinstance(value, str) and len(value) <= 4 * (
            (MAX_PREVIEW_BYTES + 2) // 3
        ):
            image = base64.b64decode(value, validate=True)
        else:
            return None
    except (ValueError, TypeError):
        return None
    if len(image) <= MAX_PREVIEW_BYTES and image.startswith(bytes((255, 216, 255))):
        return PREVIEW_PREFIX + base64.b64encode(image).decode("ascii")
    return None


def preview_reference(payload: dict) -> str | None:
    """Keep the original preview reference and the embedded fallback together."""
    raw = payload.get("_data")
    message = raw.get("message") if isinstance(raw, dict) else None
    preview = message.get("extendedTextMessage") if isinstance(message, dict) else None
    if not isinstance(preview, dict):
        return None
    path = preview.get("thumbnailDirectPath")
    key = preview.get("mediaKey")
    if isinstance(key, dict) and key.get("type") == "Buffer":
        key = key.get("data")
    try:
        if isinstance(key, list) and len(key) == 32:
            key = base64.b64encode(bytes(key)).decode("ascii")
        if (
            not isinstance(key, str)
            or len(key) != 44
            or len(base64.b64decode(key, validate=True)) != 32
        ):
            return None
    except (ValueError, TypeError):
        return None
    if (
        not isinstance(path, str)
        or not re.fullmatch(r"/[a-zA-Z0-9_?=&.%+/~:-]{1,1000}", path)
        or path.startswith("//")
    ):
        return None
    return PREVIEW_REFERENCE_PREFIX + json.dumps([path, key, preview_image(payload)])


def media_path(payload: dict) -> str | None:
    """Use only WAHA's local file route; never follow the supplied host or query."""
    media = payload.get("media")
    if not isinstance(media, dict) or media.get("mimetype") not in (
        "image/jpeg",
        "image/png",
        "image/webp",
    ):
        return None
    url = media.get("url")
    if not isinstance(url, str) or len(url) > 1000:
        return None
    try:
        path = urlsplit(url).path
    except ValueError:
        return None
    if (
        len(path) <= 900
        and re.fullmatch(r"/api/files/(?:[a-zA-Z0-9_@.-]+/)*[a-zA-Z0-9_@.-]+", path)
        and not {".", ".."}.intersection(path.split("/"))
    ):
        return path
    return None


def report_for(source, offers, matches, stamp: datetime) -> dict:
    """Explain the first parsed offer and its recent duplicates without publishing."""
    if not offers:
        return {"decision": "no_offer"}
    offer = offers[0]
    keys = fingerprints(offer)
    decision = "source_terms" if not matches else "eligible"
    if matches and any(
        abs(stamp.timestamp() - seen["at"]) <= COMPARE_WINDOW
        and set(keys).intersection(seen["keys"])
        for seen in source.telegram_seen
    ):
        decision = "duplicate_telegram"
    elif matches and any(
        item.get("matched")
        and set(keys).intersection(item.get("keys", []))
        and abs((stamp - datetime.fromisoformat(item["observed_at"])).total_seconds())
        <= COMPARE_WINDOW
        for item in source.reports
    ):
        decision = "duplicate"
    return {
        "decision": decision,
        "title": (offer.title or "")[:180],
        "price": offer.price,
        "platform": offer.platform,
        "keys": keys,
        "matched": matches,
    }


async def remember_telegram(db, user_id: int, offers, stamp: datetime) -> None:
    """Keep short-lived comparison keys for enabled WhatsApp sources only."""
    if not offers:
        return
    rows = (
        await db.scalars(
            select(WhatsAppSource)
            .where(WhatsAppSource.user_id == user_id)
            .order_by(WhatsAppSource.group_id)
            .with_for_update()
        )
    ).all()
    if not rows:
        return
    keys = list({key for offer in offers for key in fingerprints(offer)})
    timestamp = stamp.timestamp()
    for source in rows:
        if stamp < source.enabled_at:
            continue
        source.telegram_seen = [
            {"at": timestamp, "keys": keys},
            *[
                item
                for item in source.telegram_seen
                if item["at"] >= timestamp - COMPARE_WINDOW
            ],
        ][:TELEGRAM_LIMIT]
        source.reports = [
            {**item, "decision": "duplicate_telegram"}
            if item.get("matched")
            and set(keys).intersection(item.get("keys", []))
            and abs(
                (stamp - datetime.fromisoformat(item["observed_at"])).total_seconds()
            )
            <= COMPARE_WINDOW
            else item
            for item in source.reports
        ]
    await db.commit()


async def record_event(db, event: object, now: datetime) -> None:
    """Accept a fresh, owned message once, then let the shared worker process it."""
    message = incoming_message(event, now.timestamp())
    if not message:
        return
    user_id, session, group, identity, body, stamp = message
    row = (
        await db.execute(
            select(WhatsAppSource, WhatsAppConnection)
            .join(
                WhatsAppConnection,
                WhatsAppConnection.id == WhatsAppSource.connection_id,
            )
            .where(
                WhatsAppSource.user_id == user_id,
                WhatsAppConnection.user_id == user_id,
                WhatsAppSource.group_id == group,
            )
            .with_for_update(of=WhatsAppSource)
        )
    ).one_or_none()
    if not row:
        return
    source, connection = row
    if client_for(user_id, connection).session != session or stamp < int(
        source.enabled_at.timestamp()
    ):
        return
    await db.execute(
        insert(WhatsAppSourceEvent)
        .values(
            user_id=user_id,
            group_id=group,
            identity=identity,
            revision=source.revision,
            body=clean_caption(source.group_name, body),
            media_path=media_path(event["payload"])
            or preview_reference(event["payload"])
            or preview_image(event["payload"]),
            received_at=datetime.fromtimestamp(stamp, timezone.utc),
        )
        .on_conflict_do_nothing()
    )
    await db.commit()
