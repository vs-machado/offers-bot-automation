"""Process the WAHA inbox with the shared offer pipeline."""

import asyncio
import base64
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import tempfile

import httpx
from sqlalchemy import delete, select

from backend.app.core.db.session import AsyncSessionLocal
from backend.app.core.source_terms import compile_source_terms
from backend.app.core.urubu import expand_products, preserve_title
from backend.app.core.whatsapp_connections import client_for
from backend.app.core.whatsapp_source import (
    HISTORY_LIMIT,
    PREVIEW_PREFIX,
    PREVIEW_REFERENCE_PREFIX,
    report_for,
)
from backend.app.models.whatsapp_connection import WhatsAppConnection
from backend.app.models.whatsapp_source import WhatsAppSource, WhatsAppSourceEvent
from backend.app.schemas.whatsapp_policy import promotion_ttl
from backend.worker.manager import UserBotInstance
from backend.worker.posting_queue import QueuePoster
from offers_bot.message_context import promotion_context, source_timestamp
from offers_bot.parser import URL_RE

LOGGER = logging.getLogger(__name__)


async def claim_event():
    """Claim one event without retaining raw text after the transaction commits."""
    now = datetime.now(timezone.utc)
    async with AsyncSessionLocal() as db:
        await db.execute(
            delete(WhatsAppSourceEvent).where(
                WhatsAppSourceEvent.received_at < now - timedelta(minutes=11)
            )
        )
        row = await db.scalar(
            select(WhatsAppSourceEvent)
            .where(
                WhatsAppSourceEvent.claimed_at.is_(None),
                WhatsAppSourceEvent.received_at >= now - timedelta(minutes=10),
            )
            .order_by(WhatsAppSourceEvent.received_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if row is None:
            await db.commit()
            return None
        item = (
            row.user_id,
            row.group_id,
            row.identity,
            row.revision,
            row.body,
            row.media_path,
            row.received_at,
        )
        row.claimed_at = now
        row.body = None
        row.media_path = None
        await db.commit()
        return item


async def _original_preview(path: str, key: str, directory: str) -> str | None:
    """Download a link preview using the same media library as the WAHA engine."""
    target = Path(directory) / "offer-preview-original.jpg"
    try:
        with target.open("wb") as output:
            process = await asyncio.create_subprocess_exec(
                "node",
                "backend/worker/whatsapp_preview.cjs",
                stdin=asyncio.subprocess.PIPE,
                stdout=output,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                await asyncio.wait_for(
                    process.communicate(json.dumps([path, key]).encode()), 8
                )
            except TimeoutError:
                process.kill()
                await process.wait()
                return None
        if process.returncode == 0 and target.stat().st_size:
            return str(target)
    except OSError:
        pass
    return None


async def _image(client, path: str, directory: str) -> str | None:
    """Materialize an embedded JPEG or download its WAHA-hosted file."""
    if path.startswith(PREVIEW_REFERENCE_PREFIX):
        try:
            reference, key, fallback = json.loads(
                path.removeprefix(PREVIEW_REFERENCE_PREFIX)
            )
        except (ValueError, TypeError):
            return None
        original = await _original_preview(reference, key, directory)
        if original or not fallback:
            return original
        path = fallback
    if path.startswith(PREVIEW_PREFIX):
        try:
            content = base64.b64decode(path.removeprefix(PREVIEW_PREFIX), validate=True)
            file = Path(directory) / "offer-preview.jpg"
            await asyncio.to_thread(file.write_bytes, content)
            return str(file)
        except (OSError, ValueError):
            return None
    if not client.base_url or not client.api_key:
        return None
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=False) as http:
            async with http.stream(
                "GET", client.base_url + path, headers={"X-Api-Key": client.api_key}
            ) as response:
                if response.status_code != 200 or response.headers.get(
                    "content-type", ""
                ).split(";")[0] not in {"image/jpeg", "image/png", "image/webp"}:
                    return None
                content = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(content) + len(chunk) > 8 * 1024 * 1024:
                        return None
                    content.extend(chunk)
        if content:
            file = Path(directory) / "offer-image"
            await asyncio.to_thread(file.write_bytes, content)
            return str(file)
    except (httpx.HTTPError, OSError):
        LOGGER.warning("Could not download a WhatsApp source image")
    return None


async def process_event(item) -> None:
    """Parse once; only publish with the current group's explicit live setting."""
    user_id, group, identity, revision, body, path, stamp = item
    source_key = f"wa:{group}:{revision}"
    if not body:
        return
    bot = UserBotInstance(user_id, AsyncSessionLocal, poster=QueuePoster(user_id))
    try:
        async with AsyncSessionLocal() as db:
            source = await db.get(WhatsAppSource, (user_id, group))
            if not source or source.revision != revision:
                return
            connection = await db.get(WhatsAppConnection, source.connection_id)
            if not connection or connection.user_id != user_id:
                return
            client = client_for(user_id, connection)
            group_name = source.group_name
            await bot.configure(db)
            bot.set_whatsapp_terms(
                source_key,
                compile_source_terms(
                    [{"source": source_key, "terms": source.allowed_terms}],
                    (source_key,),
                ).get(source_key, ()),
                compile_source_terms(
                    [{"source": source_key, "terms": source.blocked_terms}],
                    (source_key,),
                ).get(source_key, ()),
            )
        try:
            body = await expand_products(group_name, body)
            offers = await bot.parse_source_message(body) if URL_RE.search(body) else []
            if len(offers) == 1:
                offer = offers[0]
                title = preserve_title(group_name, body, offer.title)
                if title != offer.title:
                    offers = [replace(offer, title=title)]
            failed = False
        except Exception:
            LOGGER.warning("WhatsApp parser failed for user %s", user_id)
            offers = []
            failed = True
        matches = bool(offers and bot.passes_source_terms(source_key, offers[0]))
        async with AsyncSessionLocal() as db:
            source = await db.get(
                WhatsAppSource, (user_id, group), with_for_update=True
            )
            if not source or source.revision != revision:
                return
            report = (
                {"decision": "processing_failure"}
                if failed
                else report_for(source, offers, matches, stamp)
            )
            source.reports = [
                {"id": identity, "observed_at": stamp.isoformat(), **report},
                *source.reports,
            ][:HISTORY_LIMIT]
            is_live = source.mode == "publish"
            await db.commit()
            if (
                not is_live
                or not offers
                or stamp + timedelta(seconds=promotion_ttl())
                <= datetime.now(timezone.utc)
            ):
                return
            source_groups = set(
                (
                    await db.scalars(
                        select(WhatsAppSource.group_id).where(
                            WhatsAppSource.user_id == user_id
                        )
                    )
                ).all()
            ) | {group}
        token = source_timestamp.set(stamp.timestamp())
        context = promotion_context.set(
            {"identity": f"{source_key}:{identity}", "source_group_url": source_key}
        )
        try:
            with tempfile.TemporaryDirectory(prefix="offers-wa-") as directory:
                image = (
                    await _image(client, path, directory) if path and matches else None
                )
                # Per-destination deduplication stays in QueuePoster, including offers from Telegram.
                await bot.process_whatsapp_offers(
                    source_key, identity, offers, image, source_groups
                )
        finally:
            source_timestamp.reset(token)
            promotion_context.reset(context)
    finally:
        bot.close()


async def whatsapp_source_loop() -> None:
    """Drain the inbox independently from Telegram and the send queue."""
    while True:
        try:
            item = await claim_event()
            if item:
                await process_event(item)
                continue
        except Exception:
            LOGGER.exception("WhatsApp source inbox processing failed")
        await asyncio.sleep(5)
