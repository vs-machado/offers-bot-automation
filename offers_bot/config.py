from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    telegram_api_id: int
    telegram_api_hash: str
    telegram_session: str
    telegram_phone: str | None
    qr_auth_port: int
    source_chats: list[str]
    target_chats: list[str]
    ml_affiliate_tag: str
    ml_cookie_header: str
    ml_csrf_token: str
    shopee_app_id: str
    shopee_app_secret: str
    aliexpress_app_key: str
    aliexpress_app_secret: str
    aliexpress_tracking_id: str
    amazon_affiliate_tag: str
    tech_chat: str | None
    home_chat: str | None
    clothes_chat: str | None
    poll_existing_messages: bool
    database_path: Path
    browser_resolver_enabled: bool
    browser_headless: bool
    browser_timeout_ms: int
    browser_debug_dir: Path | None
    awin_publisher_id: str = ""
    awin_access_token: str = ""
    magalu_partner_id: str = ""
    magalu_promoter_id: str = ""
    magalu_store_name: str = ""
    magalu_utm_campaign: str = "divulgacao_influencer"
    ml_coupon_promotion_link: str = ""

    @property
    def target_chat(self) -> str:
        """Backward-compat: first target chat (single-target callers)."""
        return self.target_chats[0] if self.target_chats else ""


def load_settings() -> Settings:
    load_dotenv()

    missing = [
        name
        for name in (
            "TELEGRAM_API_ID",
            "TELEGRAM_API_HASH",
            "SOURCE_CHATS",
        )
        if not os.getenv(name)
    ]
    target_raw = os.getenv("TARGET_CHATS") or os.getenv("TARGET_CHAT") or ""
    if not _split_csv(target_raw):
        missing.append("TARGET_CHAT")
    if missing:
        raise RuntimeError(f"Missing required env vars: {', '.join(missing)}")

    return Settings(
        telegram_api_id=int(os.environ["TELEGRAM_API_ID"]),
        telegram_api_hash=os.environ["TELEGRAM_API_HASH"],
        telegram_session=os.getenv("TELEGRAM_SESSION", "offers_bot"),
        telegram_phone=os.getenv("TELEGRAM_PHONE"),
        qr_auth_port=int(os.getenv("QR_AUTH_PORT", "8080")),
        source_chats=_split_csv(os.environ["SOURCE_CHATS"]),
        target_chats=_split_csv(target_raw),
        ml_affiliate_tag=os.getenv("ML_AFFILIATE_TAG", "").strip(),
        ml_cookie_header=os.getenv("ML_COOKIE_HEADER", "").strip(),
        ml_csrf_token=os.getenv("ML_CSRF_TOKEN", "").strip(),
        ml_coupon_promotion_link=os.getenv("ML_COUPON_PROMOTION_LINK", ""),
        shopee_app_id=os.getenv("SHOPEE_APP_ID", "").strip(),
        shopee_app_secret=os.getenv("SHOPEE_APP_SECRET", "").strip(),
        aliexpress_app_key=os.getenv("ALIEXPRESS_APP_KEY", "").strip(),
        aliexpress_app_secret=os.getenv("ALIEXPRESS_APP_SECRET", "").strip(),
        aliexpress_tracking_id=os.getenv("ALIEXPRESS_TRACKING_ID", "").strip(),
        amazon_affiliate_tag=os.getenv("AMAZON_AFFILIATE_TAG", "").strip(),
        awin_publisher_id=os.getenv("AWIN_PUBLISHER_ID", "").strip(),
        awin_access_token=os.getenv("AWIN_ACCESS_TOKEN", "").strip(),
        magalu_partner_id=os.getenv("MAGALU_PARTNER_ID", "").strip(),
        magalu_promoter_id=os.getenv("MAGALU_PROMOTER_ID", "").strip(),
        magalu_store_name=os.getenv("MAGALU_STORE_NAME", "").strip(),
        magalu_utm_campaign=os.getenv(
            "MAGALU_UTM_CAMPAIGN", "divulgacao_influencer"
        ).strip(),
        tech_chat=os.getenv("TECH_CHAT", "").strip() or None,
        home_chat=os.getenv("HOME_CHAT", "").strip() or None,
        clothes_chat=os.getenv("CLOTHES_CHAT", "").strip() or None,
        poll_existing_messages=os.getenv("POLL_EXISTING_MESSAGES", "false").lower()
        == "true",
        database_path=Path(os.getenv("DATABASE_PATH", "data/offers.sqlite3")),
        browser_resolver_enabled=os.getenv("BROWSER_RESOLVER_ENABLED", "true").lower()
        == "true",
        browser_headless=os.getenv("BROWSER_HEADLESS", "true").lower() == "true",
        browser_timeout_ms=int(os.getenv("BROWSER_TIMEOUT_MS", "15000")),
        browser_debug_dir=Path(os.environ["BROWSER_DEBUG_DIR"])
        if os.getenv("BROWSER_DEBUG_DIR")
        else None,
    )
