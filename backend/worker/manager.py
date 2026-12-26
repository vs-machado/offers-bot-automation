import asyncio
import json
import logging
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.models.user import DestinationChannel, UserConfig
from backend.app.models.whatsapp_status import WhatsAppStatusFeed
from backend.app.core.credentials import decrypt_config
from backend.app.core.offer_categories import accepts_category, offer_category
from backend.app.core.gaming_policy import is_gaming_offer
from backend.app.core.source_terms import (
    SOURCE_ALLOWLISTS,
    SOURCE_BLACKLISTS,
    SOURCE_TERM_KEYS,
    compile_source_terms,
    matches_source_terms,
)
from backend.app.core.source_groups import approved_source
from backend.app.core.shopee_attribution import destination_sub_id
from backend.app.core.shopee_debug import save_debug_run
from backend.app.core.shopee_source import (
    ADMISSION_LIMIT,
    CONFIG_TYPE as SHOPEE_SOURCE_CONFIG,
    SOURCE_ID as SHOPEE_SOURCE_ID,
    ShopeeDebugRun,
    ShopeeSearch,
    ShopeeSourceSettings,
    evaluate_product,
    parse_product,
)
from backend.worker.shopee_source import claim_observation, recent_observations
from backend.worker.poster import BotPoster
from backend.worker.store import PgOfferStore
from backend.app.core.whatsapp_source import remember_telegram
from backend.app.core.delivery_errors import classify_failure
from offers_bot.message_context import promotion_context, source_timestamp
from offers_bot.aliexpress import AliExpressClient
from offers_bot.amazon import AmazonClient
from offers_bot.awin import AwinClient
from offers_bot.magalu import MagaluClient
from offers_bot.browser_resolver import PlaywrightProductResolver
from offers_bot.main import format_outgoing_offer
from offers_bot.mercado_livre import MercadoLivreClient, UnsupportedOfferError
from offers_bot.ml_coupon import ML_COUPON_PROMOTION_LINK
from backend.app.core.nvidia_models import CONFIG_TYPE, DEFAULT_MODELS, validate_models
from offers_bot.parser import (
    PLATFORM_ALIEXPRESS,
    PLATFORM_AMAZON,
    PLATFORM_KABUM,
    PLATFORM_MAGALU,
    PLATFORM_MERCADO_LIVRE,
    PLATFORM_SHOPEE,
    Offer,
    extract_offers_async,
)
from offers_bot.shopee import ShopeeClient

LOGGER = logging.getLogger(__name__)

PLATFORM_LABELS = {
    PLATFORM_ALIEXPRESS: "AliExpress",
    PLATFORM_AMAZON: "Amazon",
    PLATFORM_MERCADO_LIVRE: "Mercado Livre",
    PLATFORM_SHOPEE: "Shopee",
    PLATFORM_KABUM: "KaBuM",
    PLATFORM_MAGALU: "Magalu",
}


class UserBotInstance:
    """One user's persisted routing and affiliate configuration."""

    def __init__(
        self,
        user_id: int,
        db_factory: async_sessionmaker[AsyncSession],
        poster: BotPoster | None = None,
    ):
        self.user_id = user_id
        self._db_factory = db_factory
        self._poster = poster or BotPoster()
        self._source_chats: tuple[str, ...] = ()
        self._source_blacklists: dict[str, tuple[str, ...]] = {}
        self._source_allowlists: dict[str, tuple[str, ...]] = {}
        self._destination_chat_ids: tuple[str, ...] = ()
        self._destination_categories: dict[str, list[str] | None] = {}
        self._status_enabled = False
        self._ml: MercadoLivreClient | None = None
        self._amazon: AmazonClient | None = None
        self._shopee: ShopeeClient | None = None
        self._shopee_source = ShopeeSourceSettings()
        self._shopee_search_index = 0
        self._aliexpress: AliExpressClient | None = None
        self._awin: AwinClient | None = None
        self._magalu: MagaluClient | None = None
        self._config_signature: str | None = None
        self._nvidia_models = DEFAULT_MODELS
        self.whatsapp_comparison = False

    @property
    def source_chats(self) -> tuple[str, ...]:
        """Return normalized public source chats currently assigned to user."""
        return self._source_chats

    @property
    def shopee_source_active(self) -> bool:
        """Require a destination for live collection, but allow stand-alone diagnostics."""
        return bool(
            self._shopee_source.enabled
            and self._shopee
            and self._shopee.ready()
            and (
                self._shopee_source.debug_mode
                or self._matching_destination_ids("other")
                or self._status_enabled
            )
        )

    @property
    def active(self) -> bool:
        """Return whether user has sources, destinations, and ready affiliate client."""
        return bool(
            (self._source_chats or self.shopee_source_active)
            and (self._destination_chat_ids or self._status_enabled)
            and any(
                client and client.ready()
                for client in (
                    self._ml,
                    self._amazon,
                    self._shopee,
                    self._aliexpress,
                    self._awin,
                    self._magalu,
                )
            )
        )

    async def configure(
        self, db: AsyncSession, source_catalog: list[str] | None = None
    ) -> None:
        """Reload persisted routing and provider clients when configuration changes."""
        configs = await self._load_configs(db)
        from backend.worker.posting_queue import QueuePoster

        if isinstance(self._poster, QueuePoster):
            self._status_enabled = bool(
                (
                    await db.execute(
                        select(WhatsAppStatusFeed.enabled).where(
                            WhatsAppStatusFeed.user_id == self.user_id
                        )
                    )
                ).scalar_one_or_none()
            )
        try:
            self._nvidia_models = validate_models(configs.get(CONFIG_TYPE))
        except ValueError:
            self._nvidia_models = DEFAULT_MODELS
        approved = []
        for chat in self._parse_chats(configs.get("source_chats", [])):
            try:
                approved.append(approved_source(chat, source_catalog))
            except ValueError:
                LOGGER.warning("Ignoring non-catalog source for user %s", self.user_id)
        source_chats = tuple(dict.fromkeys(approved))
        destination_chat_ids = tuple(await self._load_destination_chat_ids(db))
        config_signature = json.dumps(
            {
                "configs": configs,
                "destinations": destination_chat_ids,
                "categories": self._destination_categories,
                "sources": source_chats,
            },
            sort_keys=True,
            default=str,
        )
        if config_signature == self._config_signature:
            return

        self.close()
        self._source_chats = source_chats
        self._source_blacklists = compile_source_terms(
            configs.get(SOURCE_BLACKLISTS), source_chats
        )
        self._source_allowlists = compile_source_terms(
            configs.get(SOURCE_ALLOWLISTS), source_chats
        )
        self._destination_chat_ids = destination_chat_ids

        browser_enabled = self._as_bool(configs.get("browser_resolver_enabled", True))
        browser_headless = self._as_bool(configs.get("browser_headless", True))
        browser_timeout = int(configs.get("browser_timeout_ms", 15000))
        browser_debug_value = configs.get("browser_debug_dir")
        browser_debug = Path(str(browser_debug_value)) if browser_debug_value else None

        ml_cookie = str(configs.get("ml_cookie_header", ""))

        product_url_resolver = None
        if browser_enabled and ml_cookie:
            product_url_resolver = PlaywrightProductResolver(
                headless=browser_headless,
                timeout_ms=browser_timeout,
                cookie_header=ml_cookie,
                cookie_domains=(".mercadolivre.com.br",),
                debug_dir=browser_debug,
            )

        self._ml = MercadoLivreClient(
            tag=str(configs.get("ml_affiliate_tag", "")),
            cookie_header=ml_cookie,
            csrf_token=str(configs.get("ml_csrf_token", "")),
            product_url_resolver=product_url_resolver,
            coupon_promotion_link=configs.get(ML_COUPON_PROMOTION_LINK, ""),
        )
        self._amazon = AmazonClient(
            tag=str(configs.get("amazon_affiliate_tag", "")),
            product_url_resolver=(
                PlaywrightProductResolver(
                    headless=browser_headless, timeout_ms=browser_timeout
                )
                if browser_enabled
                else None
            ),
        )
        self._shopee = ShopeeClient(
            app_id=str(configs.get("shopee_app_id", "")),
            app_secret=str(configs.get("shopee_app_secret", "")),
        )
        try:
            self._shopee_source = ShopeeSourceSettings.model_validate(
                configs.get(SHOPEE_SOURCE_CONFIG, {})
            )
        except ValueError:
            self._shopee_source = ShopeeSourceSettings()
        self._aliexpress = AliExpressClient(
            app_key=str(configs.get("aliexpress_app_key", "")),
            app_secret=str(configs.get("aliexpress_app_secret", "")),
            tracking_id=str(configs.get("aliexpress_tracking_id", "")),
        )
        self._awin = AwinClient(
            publisher_id=str(configs.get("awin_publisher_id", "")),
            access_token=str(configs.get("awin_access_token", "")),
        )
        self._magalu = MagaluClient(
            partner_id=str(configs.get("magalu_partner_id", "")),
            promoter_id=str(configs.get("magalu_promoter_id", "")),
            store_name=str(configs.get("magalu_store_name", "")),
            utm_campaign=str(
                configs.get("magalu_utm_campaign", "divulgacao_influencer")
            ),
        )
        self._config_signature = config_signature

    def close(self) -> None:
        """Close provider HTTP and browser clients owned by this user instance."""
        closed_clients: set[int] = set()
        for affiliate_client in (
            self._ml,
            self._amazon,
            self._shopee,
            self._aliexpress,
        ):
            if affiliate_client is None:
                continue
            for attribute in ("_client", "_resolver_client"):
                client = getattr(affiliate_client, attribute, None)
                if client is None or id(client) in closed_clients:
                    continue
                close = getattr(client, "close", None)
                if close:
                    close()
                closed_clients.add(id(client))

    async def process_message(
        self,
        source_chat: str,
        message_id: int,
        text: str,
        source_image_url: str | None = None,
    ) -> None:
        """Parse, deduplicate, affiliate, format, and post one source message.

        Apply source title filters before touching delivery state. Blacklist wins.
        Prefer source media for Amazon, Mercado Livre, AliExpress, and Shopee.
        """
        if source_chat not in self._source_chats:
            return
        try:
            started = time.monotonic()
            offers = await self.parse_source_message(text)
        except Exception as exc:
            await self._record_failure(
                classify_failure(exc, "processing"), "processing"
            )
            raise
        LOGGER.info(
            "User %s: parsed chat=%s message=%s offers=%s parser_ms=%.2f",
            self.user_id,
            source_chat,
            message_id,
            len(offers),
            (time.monotonic() - started) * 1000,
        )
        if self.whatsapp_comparison:
            try:
                async with self._db_factory() as db:
                    await remember_telegram(
                        db,
                        self.user_id,
                        [
                            offer
                            for offer in offers
                            if self.passes_source_terms(source_chat, offer)
                        ],
                        datetime.fromtimestamp(
                            source_timestamp.get() or time.time(), timezone.utc
                        ),
                    )
            except Exception:
                LOGGER.exception(
                    "Could not record Telegram comparison keys for user %s",
                    self.user_id,
                )
        if not self.whatsapp_comparison or self.active:
            await self._process_offers(
                source_chat, message_id, offers, source_image_url
            )

    async def parse_source_message(self, text: str) -> list[Offer]:
        """Run the shared source parser with this tenant's AI configuration."""
        return await extract_offers_async(text, nvidia_models=self._nvidia_models)

    def passes_source_terms(self, source_chat: str, offer: Offer) -> bool:
        allow = self._source_allowlists.get(source_chat, ())
        block = self._source_blacklists.get(source_chat, ())
        return not matches_source_terms(offer.title, block) and (
            not allow or matches_source_terms(offer.title, allow)
        )

    def set_whatsapp_terms(
        self, source: str, allow: tuple[str, ...], block: tuple[str, ...]
    ) -> None:
        self._source_allowlists[source] = allow
        self._source_blacklists[source] = block

    async def process_whatsapp_offers(
        self,
        source: str,
        identity: str,
        offers: list[Offer],
        image: str | None,
        source_groups: set[str],
        *,
        image_is_thumbnail: bool = False,
    ) -> None:
        """Route vetted live input through the existing affiliate and destination pipeline."""
        self._destination_chat_ids = tuple(
            chat for chat in self._destination_chat_ids if chat not in source_groups
        )
        await self._process_offers(
            source,
            int(identity[:8], 16) & 0x7FFFFFFF,
            offers,
            image,
            source_image_is_thumbnail=image_is_thumbnail,
        )

    async def collect_shopee(self) -> None:
        """Rotate through saved terms while keeping one Shopee request per poll."""
        client = self._shopee
        settings = self._shopee_source
        if not client or not self.shopee_source_active:
            return
        searches = settings.configured_searches
        index = self._shopee_search_index % len(searches)
        search = searches[index]
        self._shopee_search_index = (index + 1) % len(searches)
        try:
            nodes = await asyncio.to_thread(client.search_products, search.keyword)
        except Exception:
            if (
                settings.debug_mode
                and self._shopee_source is settings
                and self._shopee is client
            ):
                await asyncio.to_thread(
                    save_debug_run,
                    self.user_id,
                    ShopeeDebugRun(
                        observed_at=datetime.now(timezone.utc),
                        keyword=search.keyword,
                        minimum_discount=search.minimum_discount,
                        provider_error=True,
                        matching_destinations=len(
                            self._matching_destination_ids("other")
                        ),
                    ),
                )
            raise
        observed = datetime.now(timezone.utc)
        if self._shopee is not client or self._shopee_source is not settings:
            return
        if settings.debug_mode:
            await self._record_shopee_debug(nodes, settings, search, observed)
            return

        admitted = 0
        for node in nodes:
            # Configuration can be reloaded while waiting on the provider.
            if (
                self._shopee is not client
                or self._shopee_source is not settings
                or not self.shopee_source_active
            ):
                return
            entry = (
                parse_product(node, search.minimum_discount)
                if isinstance(node, dict)
                else None
            )
            if not entry or not await asyncio.to_thread(
                claim_observation,
                self.user_id,
                entry.product_key,
                entry.price,
                observed,
            ):
                continue
            if (
                self._shopee is not client
                or self._shopee_source is not settings
                or not self.shopee_source_active
            ):
                return
            token = source_timestamp.set(observed.timestamp())
            try:
                await self._process_offers(
                    SHOPEE_SOURCE_ID,
                    int(observed.timestamp()),
                    [entry.offer],
                    entry.image_url,
                )
            finally:
                source_timestamp.reset(token)
            admitted += 1
            if admitted >= ADMISSION_LIMIT:
                break

    async def _record_shopee_debug(
        self,
        nodes: list[dict],
        settings: ShopeeSourceSettings,
        search: ShopeeSearch,
        observed: datetime,
    ) -> None:
        """Explain source decisions without claiming receipts or invoking offer routing."""
        evaluated = [evaluate_product(node, search.minimum_discount) for node in nodes]
        seen = await asyncio.to_thread(
            recent_observations,
            self.user_id,
            list({entry.product_key for entry, _ in evaluated if entry}),
            observed,
        )
        if self._shopee_source is not settings:
            return
        admitted = 0
        for entry, result in evaluated:
            if not entry:
                continue
            key = (entry.product_key, entry.price)
            if key in seen:
                result.decision = "duplicate"
            elif admitted >= ADMISSION_LIMIT:
                result.decision = "poll_limit"
            else:
                seen.add(key)
                admitted += 1
        await asyncio.to_thread(
            save_debug_run,
            self.user_id,
            ShopeeDebugRun(
                observed_at=observed,
                keyword=search.keyword,
                minimum_discount=search.minimum_discount,
                matching_destinations=len(self._matching_destination_ids("other")),
                items=[result for _, result in evaluated],
            ),
        )

    async def _process_offers(
        self,
        source_chat: str,
        message_id: int,
        offers: list[Offer],
        source_image_url: str | None,
        *,
        source_image_is_thumbnail: bool = False,
    ) -> None:
        """Share routing, affiliate generation and delivery dedup across input providers."""
        processed_product_keys: set[str] = set()

        async with self._db_factory() as db:
            store = PgOfferStore(db, self.user_id)
            for offer in offers:
                category = offer_category(getattr(offer, "llm_result", None))

                context_token = promotion_context.set(
                    {
                        "title": (offer.title or "Promoção sem título")[:200],
                        "advertised_price": offer.price[:200]
                        if getattr(offer, "price", None)
                        else None,
                        "coupon": (getattr(offer, "coupon", None) or "").strip()[:200]
                        or None,
                        "platform": PLATFORM_LABELS.get(
                            getattr(offer, "platform", None)
                        ),
                        "identity": f"{source_chat}:{message_id}:{offer.url}",
                        "source_group_url": source_chat,
                        "category": category,
                        "is_gaming": is_gaming_offer(
                            offer.title or "", getattr(offer, "llm_product", None)
                        ),
                    }
                )
                failure_stage = "affiliate"
                try:
                    if not self.passes_source_terms(source_chat, offer):
                        await self._record_discard(
                            self._destination_chat_ids, "source_terms"
                        )
                        continue
                    if await store.seen(source_chat, message_id, offer.url):
                        await self._record_discard(
                            self._destination_chat_ids, "duplicate_offer"
                        )
                        continue
                    matching = self._matching_destination_ids(category)
                    await self._record_discard(
                        tuple(
                            chat
                            for chat in self._destination_chat_ids
                            if chat not in matching
                        ),
                        "category_disabled",
                    )
                    status_candidate = self._status_enabled and category != "coupon"
                    if not matching and not status_candidate:
                        continue
                    affiliate_client = self._affiliate_client_for_platform(
                        offer.platform
                    )
                    if affiliate_client is None:
                        await self._record_failure("unsupported_offer", "affiliate")
                        LOGGER.warning(
                            "User %s: unsupported platform=%s url=%s",
                            self.user_id,
                            offer.platform or "unknown",
                            offer.url,
                        )
                        await store.mark(source_chat, message_id, offer.url)
                        continue
                    ml_coupon_only = getattr(offer, "ml_coupon_only", False)
                    if not ml_coupon_only and not affiliate_client.ready():
                        await self._record_failure(
                            "affiliate_credentials_missing", "affiliate"
                        )
                        LOGGER.warning(
                            "User %s: missing %s affiliate credentials for url=%s",
                            self.user_id,
                            PLATFORM_LABELS.get(offer.platform, offer.platform),
                            offer.url,
                        )
                        continue

                    if ml_coupon_only:
                        if not isinstance(affiliate_client, MercadoLivreClient):
                            raise UnsupportedOfferError(
                                "Mercado Livre coupon client unavailable"
                            )
                        affiliate = affiliate_client.create_coupon_link(offer)
                    elif isinstance(affiliate_client, MercadoLivreClient):
                        affiliate = await asyncio.to_thread(
                            affiliate_client.create_link,
                            offer.url,
                            resolve_image=not source_image_url
                            or source_image_is_thumbnail,
                        )
                    elif (
                        isinstance(affiliate_client, AmazonClient)
                        and source_image_is_thumbnail
                    ):
                        affiliate = await asyncio.to_thread(
                            affiliate_client.create_link, offer.url, resolve_image=True
                        )
                    else:
                        affiliate = await asyncio.to_thread(
                            affiliate_client.create_link, offer.url
                        )
                    if affiliate.product_key in processed_product_keys:
                        continue
                    processed_product_keys.add(affiliate.product_key)

                    from backend.worker.posting_queue import QueuePoster

                    uses_delivery_dedup = isinstance(self._poster, QueuePoster)
                    if (
                        not uses_delivery_dedup
                        and not ml_coupon_only
                        and await store.seen_affiliate_url(affiliate.short_url)
                    ):
                        await store.mark(
                            source_chat,
                            message_id,
                            offer.url,
                            affiliate.short_url,
                            affiliate.product_key,
                        )
                        continue
                    if not uses_delivery_dedup and await store.seen_product_key(
                        affiliate.product_key
                    ):
                        await store.mark(
                            source_chat,
                            message_id,
                            offer.url,
                            affiliate.short_url,
                            affiliate.product_key,
                        )
                        continue

                    is_ali = offer.platform == PLATFORM_ALIEXPRESS
                    promotion_context.set(
                        {
                            **promotion_context.get(),
                            "product_key": affiliate.product_key,
                            "affiliate_url": affiliate.short_url,
                            "price": f"{offer.price}|{offer.card_price}",
                        }
                    )
                    failure_stage = "processing"
                    formatted_text = await format_outgoing_offer(
                        offer,
                        affiliate.short_url,
                        is_ali=is_ali,
                        affiliate_client=affiliate_client,
                        affiliate_client_for_platform=self._affiliate_client_for_platform,
                    )
                    failure_stage = "posting"
                    preferred_source_image = source_image_url
                    if source_image_is_thumbnail and affiliate.image_url:
                        preferred_source_image = None
                    if status_candidate:
                        from backend.worker.whatsapp_status import capture_candidate

                        try:
                            await asyncio.to_thread(
                                capture_candidate,
                                self.user_id,
                                promotion_context.get(),
                                formatted_text,
                                source_timestamp.get(),
                                preferred_source_image,
                                affiliate.image_url,
                            )
                        except Exception:
                            LOGGER.exception(
                                "Could not capture Status candidate for user %s",
                                self.user_id,
                            )
                    await self._send_offer_with_image(
                        formatted_text,
                        affiliate.image_url,
                        preferred_source_image
                        if offer.platform
                        in (
                            PLATFORM_AMAZON,
                            PLATFORM_MERCADO_LIVRE,
                            PLATFORM_ALIEXPRESS,
                            PLATFORM_SHOPEE,
                        )
                        else None,
                        shopee_origin=(
                            affiliate.origin_url
                            if isinstance(affiliate_client, ShopeeClient)
                            else None
                        ),
                    )
                    await store.mark(
                        source_chat,
                        message_id,
                        offer.url,
                        affiliate.short_url,
                        affiliate.product_key,
                    )
                    LOGGER.info("User %s: processed offer %s", self.user_id, offer.url)
                except UnsupportedOfferError as exc:
                    await self._record_failure("unsupported_offer", "affiliate")
                    LOGGER.warning(
                        "User %s: unsupported %s: %s", self.user_id, offer.url, exc
                    )
                    await store.mark(source_chat, message_id, offer.url)
                except Exception as exc:
                    if failure_stage != "posting":
                        await self._record_failure(
                            classify_failure(
                                exc, failure_stage, PLATFORM_LABELS.get(offer.platform)
                            ),
                            failure_stage,
                        )
                    LOGGER.exception(
                        "User %s: failed to process %s", self.user_id, offer.url
                    )
                finally:
                    promotion_context.reset(context_token)

    async def _record_failure(self, reason: str, stage: str) -> None:
        """Keep audit failures from interrupting other users' message processing."""
        from backend.worker.posting_queue import QueuePoster

        if isinstance(self._poster, QueuePoster):
            try:
                await self._poster.record_failure(
                    self._matching_destination_ids(
                        promotion_context.get().get("category", "other")
                    ),
                    reason,
                    stage,
                )
            except Exception:
                LOGGER.exception(
                    "Could not record processing failure for user %s", self.user_id
                )

    async def _record_discard(self, chat_ids: tuple[str, ...], reason: str) -> None:
        """Keep discarded routing outcomes visible without interrupting ingestion."""
        from backend.worker.posting_queue import QueuePoster

        if chat_ids and isinstance(self._poster, QueuePoster):
            try:
                await self._poster.record_discard(chat_ids, reason)
            except Exception:
                LOGGER.exception("Could not record discard for user %s", self.user_id)

    async def _send_offer_with_image(
        self,
        text: str,
        affiliate_image_url: str | None,
        source_image_url: str | None,
        *,
        shopee_origin: str | None = None,
    ) -> None:
        image_url = source_image_url or affiliate_image_url
        from backend.worker.posting_queue import QueuePoster

        if isinstance(self._poster, QueuePoster):
            if shopee_origin:
                await self._send_offer(
                    text, image_file=image_url, shopee_origin=shopee_origin
                )
            else:
                await self._send_offer(text, image_file=image_url)
            return
        temp_image_path = None
        try:
            if image_url:
                if os.path.isfile(image_url):
                    await self._send_offer(text, image_file=image_url)
                    return
                temp_image_path = await self._download_image(image_url)
            await self._send_offer(text, image_file=temp_image_path)
        except Exception as exc:
            if temp_image_path:
                LOGGER.warning("User %s: failed to send image: %s", self.user_id, exc)
                await self._send_offer(text)
            else:
                raise
        finally:
            if temp_image_path and os.path.exists(temp_image_path):
                os.remove(temp_image_path)

    async def _download_image(self, image_url: str) -> str:
        async with httpx.AsyncClient(follow_redirects=True, timeout=20) as client:
            response = await client.get(image_url)
            response.raise_for_status()
        fd, path = tempfile.mkstemp(suffix=".jpg")
        with os.fdopen(fd, "wb") as image_file:
            image_file.write(response.content)
        return path

    async def _send_offer(
        self,
        text: str,
        image_file: str | None = None,
        *,
        shopee_origin: str | None = None,
    ) -> None:
        from backend.worker.posting_queue import QueuePoster

        destinations = self._matching_destination_ids(
            promotion_context.get().get("category", "other")
        )
        if isinstance(self._poster, QueuePoster):
            link_slots = asyncio.Semaphore(4)

            async def send_to(chat_id: str):
                context = promotion_context.get()
                original = context.get("affiliate_url")
                client = self._shopee
                if not (shopee_origin and original and original in text and client):
                    return await self._poster.send_offer(
                        chat_id, text, image_file=image_file, parse_mode="Markdown"
                    )
                try:
                    async with link_slots:
                        tagged = await asyncio.to_thread(
                            client.short_link,
                            shopee_origin,
                            destination_sub_id(self.user_id, chat_id),
                        )
                except Exception:
                    LOGGER.warning(
                        "Could not tag Shopee link for user %s", self.user_id
                    )
                    tagged = original
                token = promotion_context.set({**context, "affiliate_url": tagged})
                try:
                    return await self._poster.send_offer(
                        chat_id,
                        text.replace(original, tagged),
                        image_file=image_file,
                        parse_mode="Markdown",
                    )
                finally:
                    promotion_context.reset(token)

            results = await asyncio.gather(
                *(send_to(chat_id) for chat_id in destinations),
                return_exceptions=True,
            )
            for result in results:
                if isinstance(result, BaseException):
                    raise result
            return
        for chat_id in destinations:
            await self._poster.send_offer(
                chat_id, text, image_file=image_file, parse_mode="Markdown"
            )

    def _matching_destination_ids(self, category: str) -> tuple[str, ...]:
        return tuple(
            chat_id
            for chat_id in self._destination_chat_ids
            if accepts_category(self._destination_categories.get(chat_id), category)
        )

    async def _load_configs(self, db: AsyncSession) -> dict[str, object]:
        stmt = select(UserConfig).where(UserConfig.user_id == self.user_id)
        result = await db.execute(stmt)
        configs: dict[str, object] = {}
        for row in result.scalars().all():
            data = decrypt_config(row.config_data, row.user_id, row.config_type)
            if row.config_type in (CONFIG_TYPE, SHOPEE_SOURCE_CONFIG):
                configs[row.config_type] = data
            elif isinstance(data, dict):
                if row.config_type == "source_chats":
                    for key in SOURCE_TERM_KEYS:
                        configs[key] = data.get(key)
                configs.update(
                    {
                        key: value
                        for key, value in data.items()
                        if key not in (CONFIG_TYPE, SHOPEE_SOURCE_CONFIG)
                        and key not in SOURCE_TERM_KEYS
                        and (key != "source_chats" or row.config_type == "source_chats")
                        and (
                            key != ML_COUPON_PROMOTION_LINK
                            or row.config_type == "mercado_livre"
                        )
                    }
                )
            elif row.config_type != ML_COUPON_PROMOTION_LINK:
                configs[row.config_type] = data
        return configs

    async def _load_destination_chat_ids(self, db: AsyncSession) -> list[str]:
        stmt = select(DestinationChannel).where(
            DestinationChannel.user_id == self.user_id,
            DestinationChannel.enabled.is_(True),
        )
        result = await db.execute(stmt)
        destinations = result.scalars().all()
        self._destination_categories = {
            destination.chat_id: getattr(destination, "categories", None)
            for destination in destinations
        }
        return [destination.chat_id for destination in destinations]

    @staticmethod
    def _parse_chats(raw: object) -> list[str]:
        if isinstance(raw, list):
            return [str(chat).strip() for chat in raw if str(chat).strip()]
        if isinstance(raw, str):
            return [chat.strip() for chat in raw.split(",") if chat.strip()]
        return []

    @staticmethod
    def _as_bool(value: object) -> bool:
        if isinstance(value, bool):
            return value
        return str(value).lower() == "true"

    def _affiliate_client_for_platform(self, platform: str):
        if platform == PLATFORM_MERCADO_LIVRE:
            return self._ml
        if platform == PLATFORM_AMAZON:
            return self._amazon
        if platform == PLATFORM_SHOPEE:
            return self._shopee
        if platform == PLATFORM_ALIEXPRESS:
            return self._aliexpress
        if platform == PLATFORM_KABUM:
            return self._awin
        if platform == PLATFORM_MAGALU:
            return self._magalu
        return None
