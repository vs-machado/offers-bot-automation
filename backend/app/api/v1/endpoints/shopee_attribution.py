import asyncio
import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.v1.endpoints.auth import get_current_user
from backend.app.core.credentials import decrypt_config
from backend.app.core.db.session import get_db
from backend.app.core.shopee_attribution import (
    destination_sub_id,
    summarize_conversions,
)
from backend.app.models.user import DestinationChannel, User, UserConfig
from backend.app.core.shopee_api import ShopeeAPI

router = APIRouter()
LOGGER = logging.getLogger(__name__)
REPORT_DAYS = 7


@router.get("/me/shopee-attribution")
async def shopee_attribution(
    response: Response,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Read the user's Shopee report and return aggregates for owned destinations only."""
    response.headers["Cache-Control"] = "no-store"
    row = await db.scalar(
        select(UserConfig)
        .where(UserConfig.user_id == user.id, UserConfig.config_type == "shopee")
        .order_by(UserConfig.id)
        .limit(1)
    )
    values = decrypt_config(row.config_data, user.id, "shopee") if row else {}
    app_id, secret = values.get("shopee_app_id"), values.get("shopee_app_secret")
    if not app_id or not secret:
        raise HTTPException(400, "Configure as credenciais da Shopee primeiro.")
    rows = await db.scalars(
        select(DestinationChannel)
        .where(DestinationChannel.user_id == user.id)
        .order_by(DestinationChannel.id)
    )
    destinations = {
        destination_sub_id(user.id, row.chat_id): {
            "chat_id": row.chat_id,
            "title": row.title or row.chat_id,
            "platform": row.platform,
        }
        for row in rows
    }
    # Release the read transaction before waiting on the external service.
    await db.rollback()

    def fetch():
        with_client = ShopeeAPI(str(app_id), str(secret))
        try:
            end = int(time.time())
            return summarize_conversions(
                with_client.conversion_pages(end - REPORT_DAYS * 86400, end),
                destinations,
            )
        finally:
            with_client.close()

    try:
        report = await asyncio.to_thread(fetch) if destinations else []
    except Exception:
        LOGGER.warning("Shopee conversion report unavailable")
        raise HTTPException(
            502, "Relatório da Shopee indisponível no momento."
        ) from None
    return {"days": REPORT_DAYS, "destinations": report}
