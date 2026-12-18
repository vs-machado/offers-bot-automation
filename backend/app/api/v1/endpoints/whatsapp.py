"""Authenticated WhatsApp connection endpoints; no client-supplied session names."""

import base64
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from backend.app.api.v1.endpoints.auth import get_current_user
from backend.app.core.db.session import get_db
from backend.app.core.whatsapp_connections import (
    client_for,
    ensure_primary,
    owned_connection,
)
from backend.app.models.whatsapp_connection import (
    WhatsAppConnection,
    WhatsAppConnectionState,
)
from backend.app.models.user import DestinationChannel, User, UserConfig
from backend.app.core.credentials import encrypt_config
from backend.app.core.status_image_config import (
    CONFIG_TYPE,
    image_config,
    valid_api_key,
)
from backend.app.models.whatsapp_source import WhatsAppSource
from backend.app.models.whatsapp_policy import (
    WhatsAppDeliveryPolicy,
    WhatsAppDeliveryState,
)
from backend.app.models.whatsapp_status import (
    WhatsAppStatusCandidate,
    WhatsAppStatusFeed,
)
from backend.app.schemas.whatsapp_status import STATUS_CHAT, StatusSettings
from backend.app.schemas.whatsapp_policy import (
    WhatsAppPolicy,
    promotion_ttl,
    new_connection_policy,
)
from backend.app.core.delivery_errors import REASONS
from backend.worker.manual_whatsapp_status import (
    StatusPublicationError,
    preview_status,
    publish_manual_status,
)
from backend.worker.poster import BotPosterError

router = APIRouter(prefix="/users/me/whatsapp", tags=["WhatsApp"])


class ConnectionName(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)


class RepairConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step: Literal["prepare", "reset"]
    confirmed: StrictBool


class StatusConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")


async def get_connection(
    connection_id: int | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Resolve an owner-scoped selection before any upstream access."""
    return await owned_connection(db, user.id, connection_id)


def connection_summary(row):
    return {"id": row.id, "name": row.name, "is_default": row.is_default}


@router.get("/connections")
async def list_connections(
    response: Response,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List owned connection labels, adopting the original session without pairing again."""
    response.headers["Cache-Control"] = "no-store"
    await ensure_primary(db, user.id)
    await db.commit()
    rows = (
        (
            await db.execute(
                select(WhatsAppConnection)
                .where(WhatsAppConnection.user_id == user.id)
                .order_by(WhatsAppConnection.id)
            )
        )
        .scalars()
        .all()
    )
    return [connection_summary(row) for row in rows]


@router.post("/connections", status_code=201)
async def create_connection(
    body: ConnectionName,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Allocate a new isolated session; pairing remains an explicit operation."""
    await ensure_primary(db, user.id)
    row = WhatsAppConnection(
        user_id=user.id,
        name=body.name,
        is_default=False,
        config_data=new_connection_policy().model_dump_json(),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return connection_summary(row)


@router.put("/connections/{connection_id}")
async def rename_connection(
    connection_id: int,
    body: ConnectionName,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Rename an owned connection without changing its session or routing."""
    row = await owned_connection(db, user.id, connection_id)
    row.name = body.name
    await db.commit()
    return connection_summary(row)


@router.get("/policy")
async def get_policy(
    response: Response,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    connection=Depends(get_connection),
):
    """Return the owner's editorial limits and active circuit pauses, never upstream data."""
    response.headers["Cache-Control"] = "no-store"
    result = await db.execute(
        select(WhatsAppDeliveryPolicy).where(WhatsAppDeliveryPolicy.user_id == user.id)
    )
    stored = result.scalar_one_or_none()
    settings = (
        WhatsAppPolicy.model_validate_json(connection.config_data)
        if connection and not connection.is_default and connection.config_data
        else WhatsAppPolicy.model_validate_json(stored.config_data)
        if stored and (connection is None or connection.is_default)
        else WhatsAppPolicy()
    )
    state_model = (
        WhatsAppConnectionState
        if connection and not connection.is_default
        else WhatsAppDeliveryState
    )
    owner_filter = (
        state_model.connection_id == connection.id
        if state_model is WhatsAppConnectionState
        else state_model.user_id == user.id
    )
    result = await db.execute(
        select(state_model).where(
            owner_filter,
            state_model.paused_until > datetime.now(timezone.utc),
        )
    )
    return {
        "settings": settings.model_dump(),
        "effective_ttl_seconds": min(settings.ttl_seconds, promotion_ttl()),
        "burst_keep": 5,
        "pauses": [
            {
                "chat_id": item.chat_id or None,
                "paused_until": item.paused_until,
                "reason_message": REASONS.get(
                    item.pause_reason, "Envios temporariamente pausados."
                ),
            }
            for item in result.scalars().all()
        ],
    }


@router.put("/policy", response_model=WhatsAppPolicy)
async def save_policy(
    body: WhatsAppPolicy,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    connection=Depends(get_connection),
):
    """Validate and save account-wide limits; pending work uses the new limits on dispatch."""
    # Lock the owning row to serialize first-time policy creation as well as edits.
    await db.execute(select(User.id).where(User.id == user.id).with_for_update())
    if connection and not connection.is_default:
        connection.config_data = body.model_dump_json()
        await db.commit()
        return body
    result = await db.execute(
        select(WhatsAppDeliveryPolicy).where(WhatsAppDeliveryPolicy.user_id == user.id)
    )
    stored = result.scalar_one_or_none()
    if stored:
        stored.config_data = body.model_dump_json()
    else:
        db.add(
            WhatsAppDeliveryPolicy(user_id=user.id, config_data=body.model_dump_json())
        )
    await db.commit()
    return body


@router.post("/policy/resume", status_code=204)
async def resume_deliveries(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    connection=Depends(get_connection),
):
    """Clear this user's circuit pauses without enabling destinations or replaying work."""
    state_model = (
        WhatsAppConnectionState
        if connection and not connection.is_default
        else WhatsAppDeliveryState
    )
    owner_filter = (
        state_model.connection_id == connection.id
        if state_model is WhatsAppConnectionState
        else state_model.user_id == user.id
    )
    await db.execute(
        update(state_model)
        .where(owner_filter)
        .values(failures=0, paused_until=None, pause_reason=None)
    )
    await db.commit()


async def call(operation):
    """Translate upstream failure without leaking credentials or response bodies."""
    try:
        return await operation
    except (BotPosterError, httpx.HTTPError) as exc:
        raise HTTPException(
            400,
            str(exc)
            if isinstance(exc, BotPosterError)
            else "Não foi possível conectar ao WhatsApp.",
        ) from exc


@router.get("")
async def status(
    response: Response,
    user: User = Depends(get_current_user),
    connection=Depends(get_connection),
):
    """Read only the current user's WhatsApp connection state."""
    response.headers["Cache-Control"] = "no-store"
    return await call(client_for(user.id, connection).status(include_session=True))


@router.post("")
async def start(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    connection=Depends(get_connection),
):
    """Start pairing for the authenticated user without altering other sessions."""
    await lock_connection_lifecycle(db, user.id)
    return await call(client_for(user.id, connection).start())


async def lock_connection_lifecycle(db: AsyncSession, user_id: int) -> None:
    """Serialize app lifecycle requests against routing edits and each other."""
    await db.execute(select(User.id).where(User.id == user_id).with_for_update())


async def _status_feed(db: AsyncSession, user_id: int):
    return (
        await db.execute(
            select(WhatsAppStatusFeed).where(WhatsAppStatusFeed.user_id == user_id)
        )
    ).scalar_one_or_none()


class ArtSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: str = Field(default="", repr=False)
    accept_charges: StrictBool
    allow_automatic: StrictBool


async def _art_row(db, user_id):
    return (
        await db.execute(
            select(UserConfig)
            .where(UserConfig.user_id == user_id, UserConfig.config_type == CONFIG_TYPE)
            .order_by(UserConfig.id)
            .limit(1)
        )
    ).scalar_one_or_none()


@router.put("/status-art")
async def save_art(
    body: ArtSettings,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await lock_connection_lifecycle(db, user.id)
    row = await _art_row(db, user.id)
    if not body.accept_charges:
        await db.execute(
            delete(UserConfig).where(
                UserConfig.user_id == user.id, UserConfig.config_type == CONFIG_TYPE
            )
        )
    else:
        key = body.api_key.strip() or image_config(
            row.config_data if row else None, user.id
        ).get("api_key")
        if not valid_api_key(key):
            raise HTTPException(422, "Informe uma chave válida da API OpenAI.")
        data = encrypt_config(
            {**body.model_dump(), "api_key": key}, user.id, CONFIG_TYPE
        )
        if row:
            row.config_data = data
        else:
            db.add(
                UserConfig(user_id=user.id, config_type=CONFIG_TYPE, config_data=data)
            )
    await db.commit()
    return {
        "configured": body.accept_charges,
        "automatic": body.accept_charges and body.allow_automatic,
    }


@router.get("/status-feed")
async def get_status_feed(
    response: Response,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Read the owner's feed settings and last attempted publication only."""
    from backend.app.models.worker import PromotionDelivery

    response.headers["Cache-Control"] = "no-store"
    feed = await _status_feed(db, user.id)
    latest = (
        await db.execute(
            select(
                PromotionDelivery.status,
                PromotionDelivery.reason,
                PromotionDelivery.expires_at,
            )
            .where(
                PromotionDelivery.user_id == user.id,
                PromotionDelivery.chat_id == STATUS_CHAT,
            )
            .order_by(PromotionDelivery.created_at.desc())
            .limit(1)
        )
    ).first()
    last_result = None
    if latest:
        state, reason, expiry = latest
        if (
            expiry if expiry.tzinfo else expiry.replace(tzinfo=timezone.utc)
        ) <= datetime.now(timezone.utc):
            state = {"sending": "uncertain", "retrying": "expired"}.get(state, state)
        last_result = {"status": state, "reason": REASONS.get(reason)}
    pause = None
    if feed and feed.connection_id is not None:
        connection = await owned_connection(db, user.id, feed.connection_id)
        model, owner = (
            (WhatsAppDeliveryState, WhatsAppDeliveryState.user_id == user.id)
            if connection.is_default
            else (
                WhatsAppConnectionState,
                WhatsAppConnectionState.connection_id == connection.id,
            )
        )
        paused = (
            await db.execute(
                select(model.paused_until, model.pause_reason)
                .where(
                    owner,
                    model.chat_id.in_(("", STATUS_CHAT)),
                    model.paused_until > datetime.now(timezone.utc),
                )
                .order_by(model.paused_until.desc())
                .limit(1)
            )
        ).first()
        if paused:
            pause = {"until": paused[0], "reason": REASONS.get(paused[1])}
    art = await _art_row(db, user.id)
    config = image_config(art.config_data if art else None, user.id)
    return {
        "art": {
            "configured": bool(config),
            "automatic": config.get("allow_automatic") is True,
        },
        "settings": StatusSettings(
            **feed.settings, enabled=feed.enabled, connection_id=feed.connection_id
        )
        if feed
        else StatusSettings(),
        "last_result": last_result,
        "pause": pause,
    }


@router.put("/status-feed", response_model=StatusSettings)
async def save_status_feed(
    body: StatusSettings,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Save explicit opt-in on an owned account and invalidate unsent candidates on edits."""
    await lock_connection_lifecycle(db, user.id)
    connection = (
        await owned_connection(db, user.id, body.connection_id)
        if body.connection_id
        else None
    )
    if body.enabled and not await call(
        client_for(user.id, connection).status_images_available()
    ):
        raise HTTPException(
            409, "Status exige uma conta conectada ao WAHA NOWEB compatível."
        )
    feed = await _status_feed(db, user.id)
    values = body.model_dump(exclude={"connection_id", "enabled"})
    if not feed:
        db.add(
            WhatsAppStatusFeed(
                user_id=user.id,
                connection_id=body.connection_id,
                enabled=body.enabled,
                settings=values,
            )
        )
    elif (feed.connection_id, feed.enabled, feed.settings) != (
        body.connection_id,
        body.enabled,
        values,
    ):
        feed.connection_id, feed.enabled, feed.settings = (
            body.connection_id,
            body.enabled,
            values,
        )
        await db.execute(
            delete(WhatsAppStatusCandidate).where(
                WhatsAppStatusCandidate.user_id == user.id
            )
        )
    await db.commit()
    return body


@router.post("/status-publications/{delivery_id}/preview")
async def get_status_preview(
    delivery_id: str,
    response: Response,
    user: User = Depends(get_current_user),
):
    """Return a private preview for a fresh offer from the owner's dashboard history."""
    response.headers["Cache-Control"] = "no-store"
    try:
        preview = await preview_status(user.id, delivery_id)
    except StatusPublicationError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return {
        "image": base64.b64encode(preview.card).decode("ascii"),
        "fingerprint": preview.fingerprint(user.id, delivery_id),
        "account": preview.account,
        "audience_count": len(preview.feed.contacts),
    }


@router.post("/status-publications/{delivery_id}")
async def post_status_publication(
    delivery_id: str,
    body: StatusConfirmation,
    user: User = Depends(get_current_user),
):
    """Attempt the confirmed preview once; report its recorded delivery outcome."""
    try:
        return await publish_manual_status(user.id, delivery_id, body.fingerprint)
    except StatusPublicationError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


async def disable_status_feed(db: AsyncSession, user_id: int, connection) -> None:
    """Disable only the affected feed and discard its candidates under the lifecycle lock."""
    if connection is None:
        return
    feed = await _status_feed(db, user_id)
    if feed and feed.connection_id == connection.id:
        feed.enabled = False
        await db.execute(
            delete(WhatsAppStatusCandidate).where(
                WhatsAppStatusCandidate.user_id == user_id
            )
        )


def connection_destinations(user_id, connection):
    """Match only this connection's WhatsApp routing, including legacy primary rows."""
    if connection is None:
        routing = DestinationChannel.connection_id.is_(None)
    else:
        routing = DestinationChannel.connection_id == connection.id
        if connection.is_default:
            routing |= DestinationChannel.connection_id.is_(None)
    return (
        DestinationChannel.user_id == user_id,
        DestinationChannel.platform == "whatsapp",
        routing,
    )


@router.post("/re-pair")
async def re_pair(
    body: RepairConfirmation,
    response: Response,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    connection=Depends(get_connection),
):
    """Stop and pause an owned session, or reset its pairing after separate confirmation."""
    if not body.confirmed:
        raise HTTPException(422, "Confirme a ação antes de continuar.")
    response.headers["Cache-Control"] = "no-store"
    await lock_connection_lifecycle(db, user.id)
    client = client_for(user.id, connection)
    destinations = connection_destinations(user.id, connection)
    if body.step == "prepare":
        stopped = await call(client.prepare_repair())
        await disable_status_feed(db, user.id, connection)
        await db.execute(
            update(DestinationChannel).where(*destinations).values(enabled=False)
        )
        await db.commit()
        return stopped
    enabled = (
        await db.execute(
            select(DestinationChannel.id)
            .where(*destinations, DestinationChannel.enabled.is_(True))
            .limit(1)
        )
    ).scalar_one_or_none()
    feed = await _status_feed(db, user.id) if connection is not None else None
    if enabled is not None or (
        feed and feed.enabled and feed.connection_id == connection.id
    ):
        raise HTTPException(409, "Prepare o novo QR para pausar os envios primeiro.")
    return await call(client.repair())


@router.get("/qr")
async def qr(
    response: Response,
    user: User = Depends(get_current_user),
    connection=Depends(get_connection),
):
    """Deliver pairing QR only to its owner, with caching disabled."""
    response.headers["Cache-Control"] = "no-store"
    return {"qr": await call(client_for(user.id, connection).qr())}


@router.get("/groups")
async def groups(
    user: User = Depends(get_current_user), connection=Depends(get_connection)
):
    """List selectable groups from this user's connected WhatsApp account."""
    return await call(client_for(user.id, connection).groups())


@router.delete("", status_code=204)
async def disconnect(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    connection=Depends(get_connection),
):
    """Unlink account and disable its destinations so queued sends are cancelled."""
    await lock_connection_lifecycle(db, user.id)
    await disable_status_feed(db, user.id, connection)
    await db.execute(
        update(DestinationChannel)
        .where(*connection_destinations(user.id, connection))
        .values(enabled=False)
    )
    if connection:
        await db.execute(
            update(WhatsAppSource)
            .where(
                WhatsAppSource.user_id == user.id,
                WhatsAppSource.connection_id == connection.id,
            )
            .values(
                mode="debug",
                revision=uuid4().hex,
                enabled_at=datetime.now(timezone.utc),
            )
        )
    await db.commit()
    await lock_connection_lifecycle(db, user.id)
    try:
        await call(client_for(user.id, connection).disconnect())
    finally:
        # Close the gap between publishing the first disable and acquiring the lock again.
        await disable_status_feed(db, user.id, connection)
        await db.commit()


@router.get("/channels")
async def channels(
    user: User = Depends(get_current_user), connection=Depends(get_connection)
):
    """List only channels the current user is allowed to publish to."""
    return await call(client_for(user.id, connection).channels())
