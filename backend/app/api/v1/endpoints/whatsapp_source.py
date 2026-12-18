"""Owner settings and the private WAHA diagnostic webhook."""

from datetime import datetime, timezone
import json
import os
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
import httpx
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.v1.endpoints.auth import get_current_user
from backend.app.core.db.session import get_db
from backend.app.core.whatsapp import GROUP_ID
from backend.app.core.whatsapp_connections import client_for, owned_connection
from backend.app.core.whatsapp_source import record_event, valid_signature
from backend.app.models.user import User
from backend.app.models.whatsapp_source import WhatsAppSource
from backend.worker.poster import BotPosterError

router = APIRouter()
SOURCE_PATH = "/users/me/whatsapp/source"
BODY_LIMIT = 256 * 1024


class SourceSelection(BaseModel):
    connection_id: int = Field(gt=0)
    group_id: str = Field(max_length=60)
    mode: Literal["debug", "publish"] = "debug"
    allowed_terms: list[Annotated[str, Field(max_length=80)]] = Field(
        default_factory=list, max_length=50
    )
    blocked_terms: list[Annotated[str, Field(max_length=80)]] = Field(
        default_factory=list, max_length=50
    )


def webhook_secret() -> str:
    return os.getenv("WAHA_SOURCE_WEBHOOK_SECRET", "").strip()


@router.get(SOURCE_PATH)
async def get_source(
    response: Response,
    include_reports: bool = True,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return the selected group and recent diagnostics only to its owner."""
    response.headers["Cache-Control"] = "no-store"
    rows = (
        await db.scalars(
            select(WhatsAppSource)
            .where(WhatsAppSource.user_id == user.id)
            .order_by(WhatsAppSource.group_name)
        )
    ).all()
    return {
        "available": bool(webhook_secret()),
        "sources": [
            {
                "connection_id": source.connection_id,
                "group_id": source.group_id,
                "group_name": source.group_name,
                "mode": source.mode,
                "allowed_terms": source.allowed_terms,
                "blocked_terms": source.blocked_terms,
                "reports": [
                    {
                        k: item.get(k)
                        for k in (
                            "id",
                            "observed_at",
                            "decision",
                            "title",
                            "price",
                            "platform",
                        )
                    }
                    for item in (source.reports if include_reports else [])
                ],
            }
            for source in rows
        ],
    }


@router.put(SOURCE_PATH, status_code=204)
async def select_source(
    body: SourceSelection,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Opt in to a single group visible to the selected owned WAHA account."""
    if not webhook_secret():
        raise HTTPException(
            503, "A coleta WhatsApp ainda não foi configurada pelo administrador."
        )
    if not GROUP_ID.fullmatch(body.group_id):
        raise HTTPException(422, "Selecione um grupo do WhatsApp.")
    user_id = user.id
    connection = await owned_connection(db, user_id, body.connection_id)
    client = client_for(user_id, connection)
    await db.rollback()
    try:
        groups = await client.groups()
    except (BotPosterError, httpx.HTTPError) as exc:
        raise HTTPException(
            502, "Não foi possível consultar os grupos dessa conexão."
        ) from exc
    group = next((group for group in groups if group["id"] == body.group_id), None)
    if group is None:
        raise HTTPException(422, "O grupo não pertence à conexão selecionada.")
    await db.execute(select(User.id).where(User.id == user_id).with_for_update())
    await owned_connection(db, user_id, body.connection_id)
    source = await db.get(
        WhatsAppSource, (user_id, body.group_id), with_for_update=True
    )
    if source is None:
        existing = (
            await db.scalars(
                select(WhatsAppSource.group_id)
                .where(WhatsAppSource.user_id == user_id)
                .limit(20)
            )
        ).all()
        if len(existing) >= 20:
            raise HTTPException(
                409, "Você pode configurar até 20 grupos de origem do WhatsApp."
            )
        source = WhatsAppSource(
            user_id=user_id, group_id=body.group_id, reports=[], telegram_seen=[]
        )
        db.add(source)
    allowed = list(
        dict.fromkeys(term.strip() for term in body.allowed_terms if term.strip())
    )
    blocked = list(
        dict.fromkeys(term.strip() for term in body.blocked_terms if term.strip())
    )
    if (
        source.connection_id,
        source.mode,
        source.allowed_terms,
        source.blocked_terms,
    ) != (body.connection_id, body.mode, allowed, blocked):
        if source.connection_id != body.connection_id:
            source.reports = []
            source.telegram_seen = []
        source.connection_id = body.connection_id
        source.enabled_at = datetime.now(timezone.utc)
        source.mode = body.mode
        source.allowed_terms = allowed
        source.blocked_terms = blocked
        source.revision = uuid4().hex
    source.group_name = str(group["name"])[:150]
    await db.commit()


@router.delete(SOURCE_PATH + "/{group_id}", status_code=204)
async def disable_source(
    group_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Stop collecting and remove this owner's diagnostic reports."""
    await db.execute(select(User.id).where(User.id == user.id).with_for_update())
    await db.execute(
        delete(WhatsAppSource).where(
            WhatsAppSource.user_id == user.id, WhatsAppSource.group_id == group_id
        )
    )
    await db.commit()


@router.post("/internal/waha/source-events", status_code=204, include_in_schema=False)
async def source_event(request: Request, db: AsyncSession = Depends(get_db)):
    """Verify WAHA's signature before decoding or processing an incoming message."""
    secret = webhook_secret()
    if not secret:
        raise HTTPException(404)
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > BODY_LIMIT:
            raise HTTPException(413)
        raw.extend(chunk)
    if not valid_signature(
        bytes(raw), request.headers.get("X-Webhook-Hmac", ""), secret
    ):
        raise HTTPException(401)
    try:
        event = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise HTTPException(400) from exc
    await record_event(db, event, datetime.now(timezone.utc))
