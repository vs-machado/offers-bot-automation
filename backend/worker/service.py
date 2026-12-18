import asyncio
import logging
import os
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.db.session import AsyncSessionLocal
from backend.app.core.credentials import credential_cipher
from backend.app.core.source_groups import enabled_source_groups
from backend.app.models.user import UserConfig
from backend.app.models.worker import PromotionDelivery
from backend.worker.manager import UserBotInstance
from backend.app.core.shopee_source import CONFIG_TYPE as SHOPEE_SOURCE_CONFIG
from backend.worker.shopee_source import prune_observations
from backend.worker.storefront_media import prune_thumbnails
from backend.worker.telegram_reader import TelegramSourceReader
from backend.worker.website_rotation import website_monitor_loop
from backend.worker.whatsapp_status import whatsapp_status_loop
from backend.worker.x_offers import x_offers_loop
from backend.worker.whatsapp_source import whatsapp_source_loop
from backend.app.models.whatsapp_source import WhatsAppSource
from offers_bot.message_context import source_timestamp, promotion_context

LOGGER = logging.getLogger(__name__)
POLL_INTERVAL_SECONDS = 30
DELIVERY_RETENTION_DAYS = 60
DELIVERY_CLEANUP_INTERVAL_SECONDS = 24 * 60 * 60
DELIVERY_CLEANUP_BATCH_SIZE = 1000
SHOPEE_POLL_SECONDS = 300


class WorkerService:
    """Listen through shared Telethon account and route catalog subscriptions."""

    def __init__(self):
        self._bots: dict[int, UserBotInstance] = {}
        self._source_catalog: list[str] = []
        self._reader: TelegramSourceReader | None = None

    async def start(self) -> None:
        """Listen continuously and refresh user configuration every 30 seconds."""
        credential_cipher()
        LOGGER.info("Worker service starting")
        await self._sync_bots()
        reader = TelegramSourceReader(self._source_catalog)
        self._reader = reader
        sync_task = asyncio.create_task(self._sync_loop())
        cleanup_task = asyncio.create_task(self._retention_loop())
        website_task = asyncio.create_task(website_monitor_loop())
        x_task = asyncio.create_task(x_offers_loop())
        status_task = asyncio.create_task(whatsapp_status_loop())
        shopee_task = asyncio.create_task(self._shopee_loop())
        whatsapp_task = asyncio.create_task(whatsapp_source_loop())
        try:
            await reader.listen(self._receive_message)
        finally:
            sync_task.cancel()
            cleanup_task.cancel()
            website_task.cancel()
            x_task.cancel()
            status_task.cancel()
            shopee_task.cancel()
            whatsapp_task.cancel()
            await asyncio.gather(
                sync_task,
                cleanup_task,
                website_task,
                x_task,
                status_task,
                shopee_task,
                whatsapp_task,
                return_exceptions=True,
            )

    async def _shopee_loop(self) -> None:
        """Poll opted-in tenants independently of Telegram delivery and continue on failure."""
        next_prune = 0.0
        while True:
            bots = [bot for bot in self._bots.values() if bot.shopee_source_active]
            if bots and time.monotonic() >= next_prune:
                try:
                    await asyncio.to_thread(prune_observations)
                    next_prune = time.monotonic() + DELIVERY_CLEANUP_INTERVAL_SECONDS
                except Exception:
                    LOGGER.exception("Could not prune Shopee source receipts")
            for bot in bots:
                try:
                    await bot.collect_shopee()
                except Exception:
                    LOGGER.exception(
                        "Shopee source collection failed for user %s", bot.user_id
                    )
            await asyncio.sleep(SHOPEE_POLL_SECONDS)

    async def _retention_loop(self) -> None:
        """Clean history on startup and daily; retry failures without stopping ingestion."""
        while True:
            try:
                deleted = await self._cleanup_delivery_history()
                LOGGER.info("Delivery history cleanup removed %s records", deleted)
            except Exception:
                LOGGER.exception("Error during delivery history cleanup")
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
                continue
            if os.getenv("STOREFRONT_MEDIA_USER_ID"):
                try:
                    await asyncio.to_thread(prune_thumbnails)
                except Exception:
                    LOGGER.exception("Error during storefront thumbnail cleanup")
            await asyncio.sleep(DELIVERY_CLEANUP_INTERVAL_SECONDS)

    async def _cleanup_delivery_history(self) -> int:
        """Commit bounded deletions older than 60 days; preserve deduplication records."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=DELIVERY_RETENTION_DAYS)
        expired_ids = (
            select(PromotionDelivery.id)
            .where(PromotionDelivery.created_at < cutoff)
            .order_by(PromotionDelivery.created_at)
            .limit(DELIVERY_CLEANUP_BATCH_SIZE)
        )
        statement = delete(PromotionDelivery).where(
            PromotionDelivery.id.in_(expired_ids)
        )
        deleted = 0
        while True:
            async with AsyncSessionLocal() as db:
                result = await db.execute(
                    statement, execution_options={"synchronize_session": False}
                )
                await db.commit()
                deleted += result.rowcount
            if result.rowcount < DELIVERY_CLEANUP_BATCH_SIZE:
                return deleted

    async def _sync_loop(self) -> None:
        while True:
            try:
                await self._sync_bots()
            except Exception:
                LOGGER.exception("Error during worker sync")
            await asyncio.sleep(POLL_INTERVAL_SECONDS)

    async def _receive_message(self, source_chat, message_id, text, media_path):
        context_token = source_timestamp.set(source_timestamp.get() or time.time())
        promotion_token = promotion_context.set(
            {
                "identity": f"{source_chat}:{message_id}",
                "title": "Promoção não processada",
            }
        )
        try:
            await self._route_message(source_chat, message_id, text, media_path)
        finally:
            source_timestamp.reset(context_token)
            promotion_context.reset(promotion_token)

    async def _route_message(self, source_chat, message_id, text, media_path):
        for bot in list(self._bots.values()):
            if source_chat not in bot.source_chats:
                continue
            try:
                await bot.process_message(
                    source_chat, message_id, text, source_image_url=media_path
                )
            except Exception:
                LOGGER.exception(
                    "Failed to deliver source message to user %s", bot.user_id
                )

    async def _sync_bots(self) -> None:
        async with AsyncSessionLocal() as db:
            self._source_catalog = [
                group.url for group in await enabled_source_groups(db)
            ]
            if self._reader:
                await self._reader.refresh_sources(self._source_catalog)
            candidate_user_ids = await self._get_candidate_user_ids(db)
            comparison_users = set(
                (await db.scalars(select(WhatsAppSource.user_id).distinct())).all()
            )
            next_bots: dict[int, UserBotInstance] = {}
            for user_id in candidate_user_ids:
                from backend.worker.posting_queue import QueuePoster

                bot = self._bots.get(user_id) or UserBotInstance(
                    user_id, AsyncSessionLocal, poster=QueuePoster(user_id)
                )
                try:
                    await bot.configure(db, self._source_catalog)
                except Exception:
                    LOGGER.exception("Failed to configure bot for user %s", user_id)
                    continue
                bot.whatsapp_comparison = user_id in comparison_users
                if (
                    bot.active
                    or bot.shopee_source_active
                    or (bot.whatsapp_comparison and bot.source_chats)
                ):
                    next_bots[user_id] = bot
                else:
                    LOGGER.info(
                        "User %s inactive: source, destination, or affiliate config missing",
                        user_id,
                    )
                    if user_id not in self._bots:
                        bot.close()
            for user_id, bot in self._bots.items():
                if user_id not in next_bots:
                    bot.close()
            self._bots = next_bots

    async def _get_candidate_user_ids(self, db: AsyncSession) -> set[int]:
        stmt = (
            select(UserConfig.user_id)
            .where(UserConfig.config_type.in_(("source_chats", SHOPEE_SOURCE_CONFIG)))
            .distinct()
        )
        result = await db.execute(stmt)
        return {row[0] for row in result.fetchall()}

    @staticmethod
    def _message_text(text: str, links: tuple[dict[str, str], ...]) -> str:
        hidden_urls = [link["url"] for link in links if link["url"] not in text]
        if not hidden_urls:
            return text
        return "\n".join([text, *hidden_urls]).strip()

    async def shutdown(self) -> None:
        """Close active per-user clients and clear worker state."""
        LOGGER.info("Worker service shutting down")
        for bot in self._bots.values():
            bot.close()
        self._bots.clear()
