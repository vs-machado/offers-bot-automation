import asyncio

import httpx
from backend.app.core.awin import valid_credentials
from backend.app.core.magalu import MagaluClient
from backend.app.core.ml_coupon import (
    ML_COUPON_PROMOTION_LINK,
    normalize_coupon_promotion_link,
)

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from backend.app.core.nvidia_models import DEFAULT_MODELS, MODELS, validate_models
from typing import Literal
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.app.core.db.session import get_db
from backend.app.core.credentials import (
    MASK,
    decrypt_config,
    encrypt_config,
    mask_config,
    restore_masked_secrets,
)
from backend.app.models.user import DestinationChannel, Offer, User, UserConfig
from backend.app.schemas.user import (
    DestinationChannelCreate,
    DestinationChannelRead,
    SourceGroupPreviewRequest,
    UserConfigCreate,
    UserConfigRead,
    UserRead,
)
from backend.app.schemas.offer import OfferCreate, OfferRead
from backend.app.schemas.delivery import (
    DeliveryHistory,
    DeliveryMessagesRequest,
    DeliveryRepost,
    DeliveryRepostResult,
)
from backend.app.core.delivery_history import (
    get_delivery_history,
    get_delivery_messages,
)
from backend.app.core.delivery_preview import preview_delivery
from backend.app.core.shopee_debug import get_debug_runs
from backend.app.core.shopee_source import (
    CONFIG_TYPE as SHOPEE_SOURCE_CONFIG,
    ShopeeDebugRun,
    ShopeeSourceSettings,
)
from backend.app.core.manual_delivery import ManualRepostError, repost_delivery
from backend.app.core.destination_titles import populate_destination_titles
from backend.app.core.affiliate_validation import (
    MESSAGES,
    REQUIRED as REQUIRED_CONFIG_KEYS,
    amazon_tag_reason,
    validate_credentials,
)
from backend.app.schemas.affiliate_validation import (
    CredentialValidationRequest,
    CredentialValidationResult,
)
from backend.app.api.v1.endpoints.auth import get_current_user
from backend.app.core.source_terms import SOURCE_TERM_KEYS, validate_source_terms
from backend.app.core.source_groups import approved_source, enabled_source_groups
from backend.app.core.telegram_sources import fetch_source_messages
from backend.worker.poster import BotPoster, BotPosterError
from backend.app.core.integration_health import mercado_livre_health, whatsapp_health
from backend.app.api.v1.endpoints.gaming_policy import router as gaming_policy_router
from backend.app.api.v1.endpoints.shopee_attribution import (
    router as shopee_attribution_router,
)

router = APIRouter()

router.include_router(gaming_policy_router)
router.include_router(shopee_attribution_router)


@router.get("/me/shopee-source/debug", response_model=list[ShopeeDebugRun])
async def list_shopee_debug_runs(
    response: Response, current_user: User = Depends(get_current_user)
):
    """Return the current account's recent official Shopee diagnostic polls."""
    response.headers["Cache-Control"] = "no-store"
    return await asyncio.to_thread(get_debug_runs, current_user.id)


@router.get("/me/integration-health")
async def integration_health(
    response: Response,
    all_whatsapp_accounts: bool = False,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Check owned integrations without mutating sessions or returning saved secrets."""
    response.headers["Cache-Control"] = "no-store"
    result = await db.execute(
        select(UserConfig)
        .where(
            UserConfig.user_id == current_user.id,
            UserConfig.config_type == "mercado_livre",
        )
        .order_by(UserConfig.id)
    )
    config = result.scalars().first()
    values = (
        decrypt_config(config.config_data, current_user.id, "mercado_livre")
        if config
        else None
    )
    result = await db.execute(
        select(DestinationChannel.id)
        .where(
            DestinationChannel.user_id == current_user.id,
            DestinationChannel.platform == "whatsapp",
        )
        .limit(1)
    )
    has_destinations = result.scalar_one_or_none() is not None
    connections = []
    if all_whatsapp_accounts:
        from backend.app.models.whatsapp_connection import WhatsAppConnection

        has_routing = (
            select(DestinationChannel.id)
            .where(
                DestinationChannel.user_id == current_user.id,
                DestinationChannel.platform == "whatsapp",
                (DestinationChannel.connection_id == WhatsAppConnection.id)
                | (
                    WhatsAppConnection.is_default.is_(True)
                    & DestinationChannel.connection_id.is_(None)
                ),
            )
            .exists()
        )
        connections = (
            await db.execute(
                select(WhatsAppConnection, has_routing).where(
                    WhatsAppConnection.user_id == current_user.id
                )
            )
        ).all()

    async def account_health():
        if not connections:
            return await whatsapp_health(current_user.id, has_destinations)
        states = await asyncio.gather(
            *(
                whatsapp_health(
                    current_user.id,
                    has_routing,
                    None if row.is_default else row.id,
                )
                for row, has_routing in connections
            )
        )
        return next(
            (
                state
                for state in ("disconnected", "unknown", "connected")
                if state in states
            ),
            "not_configured",
        )

    whatsapp, mercado_livre = await asyncio.gather(
        account_health(),
        mercado_livre_health(values),
    )
    return {"whatsapp": whatsapp, "mercado_livre": mercado_livre}


@router.post(
    "/me/affiliate-credentials/validate", response_model=CredentialValidationResult
)
async def validate_affiliate_credentials(
    body: CredentialValidationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Probe drafts or owned saved secrets without persisting or returning secrets."""
    values = {key: value.get_secret_value() for key, value in body.config_data.items()}
    if MASK in values.values():
        result = await db.execute(
            select(UserConfig)
            .where(
                UserConfig.user_id == current_user.id,
                UserConfig.config_type == body.provider,
            )
            .order_by(UserConfig.id)
        )
        config = result.scalars().first()
        stored = (
            decrypt_config(config.config_data, config.user_id, config.config_type)
            if config
            else None
        )
        values = _restore_secrets(values, stored)
        body = CredentialValidationRequest(
            provider=body.provider, config_data=values, product_url=body.product_url
        )
    return await validate_credentials(body, current_user.id)


@router.get("/me/deliveries", response_model=DeliveryHistory)
async def list_deliveries(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    group_by_offer: bool = Query(False),
    platform: Literal[
        "amazon", "shopee", "mercado_livre", "aliexpress", "kabum", "magalu"
    ]
    | None = Query(None),
    search: str | None = Query(None, max_length=200),
    delivery_status: Literal[
        "queued",
        "retrying",
        "sending",
        "sent",
        "failed",
        "expired",
        "cancelled",
        "uncertain",
    ]
    | None = Query(None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return owned delivery outcomes, caching missing Telegram destination names."""
    await populate_destination_titles(db, current_user.id)
    return await get_delivery_history(
        db,
        current_user.id,
        page,
        limit,
        delivery_status,
        group_by_offer,
        platform,
        search,
    )


@router.post("/me/deliveries/messages", response_model=dict[str, str])
async def read_owned_delivery_messages(
    body: DeliveryMessagesRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Load saved message text for the selected deliveries without simulating a send."""
    response.headers["Cache-Control"] = "no-store"
    return await get_delivery_messages(db, current_user.id, body.ids)


@router.post(
    "/me/deliveries/{delivery_id}/repost",
    response_model=DeliveryRepostResult,
    status_code=status.HTTP_202_ACCEPTED,
)
async def repost_owned_delivery(
    delivery_id: str,
    body: DeliveryRepost,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Publish a stored offer immediately to one destination, bypassing post caps."""
    try:
        return await repost_delivery(db, current_user.id, delivery_id, body.chat_id)
    except ManualRepostError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None


@router.get("/me/deliveries/{delivery_id}/preview")
async def preview_owned_delivery(
    delivery_id: str,
    response: Response,
    current_user: User = Depends(get_current_user),
):
    """Simulate automatic delivery at the recorded destination without sending."""
    response.headers["Cache-Control"] = "no-store"
    result = await asyncio.to_thread(preview_delivery, current_user.id, delivery_id)
    if result is None:
        raise HTTPException(404, "Oferta não encontrada no seu histórico.")
    return result


def _config_response(config: UserConfig) -> dict[str, object]:
    """Return owned configuration with secret fields masked, never ciphertext."""
    return {
        "id": config.id,
        "user_id": config.user_id,
        "config_type": config.config_type,
        "config_data": mask_config(
            decrypt_config(config.config_data, config.user_id, config.config_type)
        ),
    }


def _restore_secrets(data: dict, stored: dict | None = None) -> dict:
    try:
        return restore_masked_secrets(data, stored)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


async def _preview_source_groups(
    source_chats: list[str],
    labels: dict[str, str] | None = None,
) -> dict[str, list[dict[str, object]]]:
    """Fetch recent public Telegram messages, returning empty groups on fetch errors."""
    try:
        messages_by_chat = await fetch_source_messages(source_chats)
    except Exception:
        messages_by_chat = {}

    return {
        "groups": [
            {
                "id": chat,
                "label": (labels or {}).get(chat, f"Source option {index + 1}"),
                "messages": [
                    {
                        "id": message.message_id,
                        "text": message.text,
                        "image_url": message.image_url,
                        "post_url": message.post_url,
                        "links": list(message.links),
                    }
                    for message in messages_by_chat.get(chat, [])
                ],
            }
            for index, chat in enumerate(source_chats)
        ]
    }


def _validate_config(
    config_data: UserConfigCreate, catalog: list[str] | None = None
) -> None:
    """Check required provider fields and Amazon tag syntax before persistence."""
    if config_data.config_type == "gaming_policy":
        from backend.app.core.gaming_policy import GamingPolicy
        from pydantic import ValidationError

        try:
            config_data.config_data = GamingPolicy.model_validate(
                config_data.config_data
            ).model_dump()
        except ValidationError:
            raise HTTPException(
                400,
                "Informe percentuais gamer inteiros de 0 a 100 para plataformas e destinos válidos.",
            ) from None
    if config_data.config_type == "magalu":
        allowed = {*REQUIRED_CONFIG_KEYS["magalu"], "magalu_utm_campaign"}
        values = config_data.config_data
        if set(values) - allowed or any(
            not isinstance(value, str) for value in values.values()
        ):
            raise HTTPException(status_code=400, detail=MESSAGES["invalid_format"])
        values = {key: value.strip() for key, value in values.items()}
        client = MagaluClient(
            values.get("magalu_partner_id", ""),
            values.get("magalu_promoter_id", ""),
            values.get("magalu_store_name", ""),
            values.get("magalu_utm_campaign", "divulgacao_influencer"),
        )
        if not client.ready():
            raise HTTPException(status_code=400, detail=MESSAGES["invalid_format"])
        config_data.config_data = values
    if config_data.config_type == "awin":
        values = config_data.config_data
        for key in REQUIRED_CONFIG_KEYS["awin"]:
            value = values.get(key)
            if not isinstance(value, str):
                raise HTTPException(status_code=400, detail=MESSAGES["invalid_format"])
            values[key] = value.strip()
        if not valid_credentials(
            values["awin_publisher_id"], values["awin_access_token"]
        ):
            raise HTTPException(status_code=400, detail=MESSAGES["invalid_format"])
    if (
        config_data.config_type == "mercado_livre"
        and ML_COUPON_PROMOTION_LINK in config_data.config_data
    ):
        try:
            config_data.config_data[ML_COUPON_PROMOTION_LINK] = (
                normalize_coupon_promotion_link(
                    config_data.config_data[ML_COUPON_PROMOTION_LINK]
                )
            )
        except ValueError:
            raise HTTPException(
                400,
                "Informe um link HTTPS de promoção do Mercado Livre sem parâmetros, ou deixe o campo vazio.",
            ) from None
    if config_data.config_type == "amazon":
        reason = amazon_tag_reason(config_data.config_data.get("amazon_affiliate_tag"))
        if reason != "locally_valid":
            detail: dict[str, object] = {"message": MESSAGES[reason]}
            if reason == "missing_fields":
                detail["missing_keys"] = ["amazon_affiliate_tag"]
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
        config_data.config_data["amazon_affiliate_tag"] = config_data.config_data[
            "amazon_affiliate_tag"
        ].strip()
        return
    if config_data.config_type == "nvidia_models":
        try:
            primary, secondary = validate_models(config_data.config_data)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        config_data.config_data = {"primary": primary, "secondary": secondary}
    if config_data.config_type == "source_chats":
        chats = config_data.config_data.get("source_chats")
        try:
            if not isinstance(chats, list) or any(
                not isinstance(chat, str) for chat in chats
            ):
                raise ValueError("Selecione os grupos de origem na lista disponível.")
            source_data = {
                "source_chats": list(
                    dict.fromkeys(approved_source(chat, catalog) for chat in chats)
                )
            }
            for key in SOURCE_TERM_KEYS:
                if key in config_data.config_data:
                    entries = validate_source_terms(
                        config_data.config_data[key], catalog
                    )
                    if entries:
                        source_data[key] = entries
            config_data.config_data = source_data
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    required_keys = REQUIRED_CONFIG_KEYS.get(config_data.config_type)
    if config_data.config_type == SHOPEE_SOURCE_CONFIG:
        try:
            config_data.config_data = ShopeeSourceSettings.model_validate(
                config_data.config_data
            ).model_dump(exclude_none=True)
        except ValueError as exc:
            raise HTTPException(
                400,
                "Use até cinco termos diferentes de 3 a 80 caracteres e descontos mínimos de 1 a 90%. Para ativar a coleta, adicione pelo menos uma busca.",
            ) from exc
    if not required_keys:
        return

    missing = [
        key for key in required_keys if not str(config_data.config_data.get(key, ""))
    ]
    if missing:
        provider_name = {
            "amazon": "Amazon",
            "mercado_livre": "Mercado Livre",
            "shopee": "Shopee",
            "aliexpress": "AliExpress",
            "awin": "Awin (KaBuM)",
            "magalu": "Magalu",
        }.get(config_data.config_type, "seu programa de afiliados")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "message": f"Preencha os campos obrigatórios para configurar {provider_name}.",
                "missing_keys": missing,
            },
        )


async def _verify_destination_enabled(
    chat_id: str,
    enabled: bool,
    platform: str = "telegram",
    user_id: int | None = None,
    chat_type: str = "group",
    connection=None,
) -> None:
    """Confirm platform bot can post before enabling a destination."""
    if not enabled:
        return
    try:
        if platform == "whatsapp":
            from backend.app.core.whatsapp_connections import client_for

            await client_for(user_id, connection).verify_destination(chat_id, chat_type)
            return
        can_post = await BotPoster().can_post(chat_id)
    except BotPosterError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            400, "Não foi possível verificar conexão e permissões do destino."
        ) from exc
    if not can_post:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="O bot não tem permissão para publicar neste grupo ou canal. Confira as permissões de administrador.",
        )


@router.get("/me/configs", response_model=list[UserConfigRead])
async def list_configs(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return configuration records belonging to authenticated user."""
    statement = (
        select(UserConfig)
        .where(UserConfig.user_id == current_user.id)
        .order_by(UserConfig.id)
    )
    result = await db.execute(statement)
    configs = result.scalars().all()
    return [_config_response(config) for config in configs]


@router.get("/me", response_model=UserRead)
async def read_current_user(
    current_user: User = Depends(get_current_user),
):
    """Return authenticated user's profile."""
    return current_user


@router.get("/me/source-groups")
async def list_available_source_groups(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List the enabled operator catalog without fetching Telegram HTML previews."""
    return [
        {"url": group.url, "label": group.label}
        for group in await enabled_source_groups(db)
    ]


@router.get("/me/source-groups/messages")
async def list_source_group_messages(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return recent messages from configured default source groups."""
    groups = await enabled_source_groups(db)
    return await _preview_source_groups(
        [group.url for group in groups], {group.url: group.label for group in groups}
    )


@router.post("/me/source-groups/preview")
async def preview_source_group(
    preview_data: SourceGroupPreviewRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Preview recent messages from one public Telegram source."""
    try:
        groups = await enabled_source_groups(db)
        chat = approved_source(preview_data.chat, [group.url for group in groups])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not chat:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Informe um grupo de origem do catálogo.",
        )

    response = await _preview_source_groups([chat])
    groups = response["groups"]
    if groups:
        groups[0]["label"] = "Catalog source"
    return response


@router.get("/me/nvidia-models")
async def nvidia_model_catalog(current_user: User = Depends(get_current_user)):
    """Return verified parser models and their default order."""
    return {
        "models": MODELS,
        "primary": DEFAULT_MODELS[0],
        "secondary": DEFAULT_MODELS[1],
    }


@router.post(
    "/me/configs", response_model=UserConfigRead, status_code=status.HTTP_201_CREATED
)
async def create_config(
    config_data: UserConfigCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Persist one configuration record for authenticated user."""
    catalog = (
        [group.url for group in await enabled_source_groups(db)]
        if config_data.config_type == "source_chats"
        else None
    )
    config_data.config_data = _restore_secrets(config_data.config_data)
    _validate_config(config_data, catalog)
    new_config = UserConfig(
        user_id=current_user.id,
        config_type=config_data.config_type,
        config_data=encrypt_config(
            config_data.config_data, current_user.id, config_data.config_type
        ),
    )
    db.add(new_config)
    await db.commit()
    await db.refresh(new_config)
    return _config_response(new_config)


@router.put("/me/configs/{config_id}", response_model=UserConfigRead)
async def update_config(
    config_id: int,
    config_data: UserConfigCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Replace owned configuration record after provider validation."""
    catalog = (
        [group.url for group in await enabled_source_groups(db)]
        if config_data.config_type == "source_chats"
        else None
    )
    statement = select(UserConfig).where(
        UserConfig.id == config_id, UserConfig.user_id == current_user.id
    )
    result = await db.execute(statement)
    config = result.scalar_one_or_none()
    if not config:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Configuração não encontrada."
        )

    stored = (
        decrypt_config(config.config_data, config.user_id, config.config_type)
        if config.config_type == config_data.config_type
        else None
    )
    config_data.config_data = _restore_secrets(config_data.config_data, stored)
    if config_data.config_type == "mercado_livre" and isinstance(stored, dict):
        for key in stored:
            config_data.config_data.setdefault(key, stored[key])
    # Older clients update the selection alone; only an explicit list replaces the filters.
    if config_data.config_type == "source_chats" and isinstance(stored, dict):
        for key in SOURCE_TERM_KEYS:
            entries = stored.get(key)
            if key not in config_data.config_data and isinstance(entries, list):
                config_data.config_data[key] = [
                    entry
                    for entry in entries
                    if isinstance(entry, dict)
                    and entry.get("source") in (catalog or [])
                ]
    _validate_config(config_data, catalog)
    config.config_type = config_data.config_type
    config.config_data = encrypt_config(
        config_data.config_data, current_user.id, config_data.config_type
    )
    await db.commit()
    await db.refresh(config)
    return _config_response(config)


@router.delete("/me/configs/{config_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_config(
    config_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete configuration record owned by authenticated user."""
    statement = select(UserConfig).where(
        UserConfig.id == config_id, UserConfig.user_id == current_user.id
    )
    result = await db.execute(statement)
    config = result.scalar_one_or_none()
    if not config:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Configuração não encontrada."
        )

    await db.delete(config)
    await db.commit()


@router.get("/me/destinations", response_model=list[DestinationChannelRead])
async def list_destinations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return owned destinations and cache missing Telegram names when available."""
    statement = select(DestinationChannel).where(
        DestinationChannel.user_id == current_user.id
    )
    result = await db.execute(statement)
    destinations = list(result.scalars().all())
    await populate_destination_titles(db, current_user.id, destinations)
    return destinations


@router.post(
    "/me/destinations",
    response_model=DestinationChannelRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_destination(
    destination_data: DestinationChannelCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Verify and persist one destination chat for authenticated user."""
    from backend.app.core.whatsapp_connections import owned_connection, validate_routing

    connection = None
    if destination_data.platform == "whatsapp":
        connection = await owned_connection(
            db, current_user.id, destination_data.connection_id
        )
        await validate_routing(
            db,
            current_user.id,
            connection,
            destination_data.chat_id,
            destination_data.chat_type,
            destination_data.enabled,
        )
    await _verify_destination_enabled(
        destination_data.chat_id,
        destination_data.enabled,
        destination_data.platform,
        current_user.id,
        destination_data.chat_type,
        connection,
    )
    new_destination = DestinationChannel(
        user_id=current_user.id,
        chat_id=destination_data.chat_id,
        title=destination_data.title
        or (
            await BotPoster().get_chat_title(destination_data.chat_id)
            if destination_data.platform == "telegram"
            else None
        ),
        chat_type=destination_data.chat_type,
        enabled=destination_data.enabled,
        platform=destination_data.platform,
        categories=destination_data.categories,
        connection_id=connection.id if connection else None,
    )
    db.add(new_destination)
    await db.commit()
    await db.refresh(new_destination)
    return new_destination


@router.put("/me/destinations/{destination_id}", response_model=DestinationChannelRead)
async def update_destination(
    destination_id: int,
    destination_data: DestinationChannelCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Replace owned destination details after posting-access verification."""
    statement = select(DestinationChannel).where(
        DestinationChannel.id == destination_id,
        DestinationChannel.user_id == current_user.id,
    )
    result = await db.execute(statement)
    destination = result.scalar_one_or_none()
    if not destination:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grupo ou canal de publicação não encontrado.",
        )

    from backend.app.core.whatsapp_connections import owned_connection, validate_routing

    connection = None
    if destination_data.platform == "whatsapp":
        requested_id = destination_data.connection_id
        if "connection_id" not in destination_data.model_fields_set:
            requested_id = destination.connection_id
        connection = await owned_connection(db, current_user.id, requested_id)
        await validate_routing(
            db,
            current_user.id,
            connection,
            destination_data.chat_id,
            destination_data.chat_type,
            destination_data.enabled,
            destination.id,
        )
    await _verify_destination_enabled(
        destination_data.chat_id,
        destination_data.enabled,
        destination_data.platform,
        current_user.id,
        destination_data.chat_type,
        connection,
    )

    destination.chat_id = destination_data.chat_id
    destination.title = destination_data.title or (
        await BotPoster().get_chat_title(destination_data.chat_id)
        if destination_data.platform == "telegram"
        else None
    )
    destination.chat_type = destination_data.chat_type
    destination.enabled = destination_data.enabled
    destination.platform = destination_data.platform
    destination.categories = destination_data.categories
    destination.connection_id = connection.id if connection else None
    await db.commit()
    await db.refresh(destination)
    return destination


@router.delete(
    "/me/destinations/{destination_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_destination(
    destination_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete destination chat owned by authenticated user."""
    statement = select(DestinationChannel).where(
        DestinationChannel.id == destination_id,
        DestinationChannel.user_id == current_user.id,
    )
    result = await db.execute(statement)
    destination = result.scalar_one_or_none()
    if not destination:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grupo ou canal de publicação não encontrado.",
        )

    await db.delete(destination)
    await db.commit()


@router.get("/me/offers", response_model=list[OfferRead])
async def list_offers(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return offer records belonging to authenticated user."""
    statement = select(Offer).where(Offer.user_id == current_user.id)
    result = await db.execute(statement)
    return result.scalars().all()


@router.post(
    "/me/offers", response_model=OfferRead, status_code=status.HTTP_201_CREATED
)
async def create_offer(
    offer_data: OfferCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Persist one offer record for authenticated user."""
    new_offer = Offer(
        user_id=current_user.id,
        platform=offer_data.platform,
        product_url=offer_data.product_url,
        title=offer_data.title,
        price=offer_data.price,
        currency=offer_data.currency,
        affiliate_url=offer_data.affiliate_url,
    )
    db.add(new_offer)
    await db.commit()
    await db.refresh(new_offer)
    return new_offer


@router.put("/me/offers/{offer_id}", response_model=OfferRead)
async def update_offer(
    offer_id: int,
    offer_data: OfferCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Replace offer record owned by authenticated user."""
    statement = select(Offer).where(
        Offer.id == offer_id, Offer.user_id == current_user.id
    )
    result = await db.execute(statement)
    offer = result.scalar_one_or_none()
    if not offer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Oferta não encontrada."
        )

    offer.platform = offer_data.platform
    offer.product_url = offer_data.product_url
    offer.title = offer_data.title
    offer.price = offer_data.price
    offer.currency = offer_data.currency
    offer.affiliate_url = offer_data.affiliate_url
    await db.commit()
    await db.refresh(offer)
    return offer


@router.delete("/me/offers/{offer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_offer(
    offer_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete offer record owned by authenticated user."""
    statement = select(Offer).where(
        Offer.id == offer_id, Offer.user_id == current_user.id
    )
    result = await db.execute(statement)
    offer = result.scalar_one_or_none()
    if not offer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Oferta não encontrada."
        )

    await db.delete(offer)
    await db.commit()
