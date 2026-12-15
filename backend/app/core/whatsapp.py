"""Tenant-scoped WAHA access; operator credentials never reach browser clients."""

import base64
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import os
import re
from urllib.parse import quote

import httpx

from backend.app.core.whatsapp_formatting import format_whatsapp_offer
from backend.worker.poster import BotPosterError

GROUP_ID = re.compile(r"^\d+(?:-\d+)?@g\.us$")
CHANNEL_ID = re.compile(r"^\d+@newsletter$")


def session_name(user_id: int) -> str:
    """Derive an isolated session from authenticated application identity."""
    return f"offers-user-{user_id}"


def _retry_after(value: str) -> int | None:
    if value.isascii() and value.isdigit() and len(value) <= 9:
        return int(value)
    if value:
        try:
            until = parsedate_to_datetime(value)
            if until.tzinfo is None:
                until = until.replace(tzinfo=timezone.utc)
            delay = (until - datetime.now(timezone.utc)).total_seconds()
            return max(0, int(delay) + 1)
        except (TypeError, ValueError, OverflowError):
            pass
    return None


class WahaClient:
    def __init__(self, user_id: int, connection_id: int | None = None):
        if not isinstance(user_id, int) or user_id < 1:
            raise ValueError("Authenticated user ID is required")
        self.session = session_name(user_id)
        if connection_id is not None:
            if not isinstance(connection_id, int) or connection_id < 1:
                raise ValueError("Validated connection ID is required")
            self.session += f"-connection-{connection_id}"
        self.base_url = os.getenv("WAHA_BASE_URL", "").rstrip("/")
        self.api_key = os.getenv("WAHA_API_KEY", "")

    async def request(self, method: str, path: str, body=None, timeout=20):
        """Call a fixed WAHA endpoint without exposing upstream response details."""
        if not self.base_url or not self.api_key:
            raise BotPosterError(
                "Integração WhatsApp não configurada pelo administrador."
            )
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.request(
                method,
                f"{self.base_url}/api/{path}",
                headers={"X-Api-Key": self.api_key},
                json=body,
            )
        if response.is_error:
            raise BotPosterError(
                "WhatsApp indisponível. Confira conexão e permissões do grupo.",
                status_code=response.status_code,
                retry_after=_retry_after(response.headers.get("retry-after", "")),
            )
        return response

    async def status(self, *, include_session: bool = False) -> dict:
        """Return only connection state and account display name for this tenant."""
        missing = {"session_exists": False} if include_session else {}
        if not self.base_url or not self.api_key:
            return {"status": "UNCONFIGURED", "name": None, **missing}
        try:
            response = await self.request("GET", f"sessions/{self.session}")
        except BotPosterError as exc:
            if exc.status_code == 404:
                return {"status": "STOPPED", "name": None, **missing}
            raise
        data = response.json()
        return {
            "status": data.get("status", "STOPPED"),
            "name": (data.get("me") or {}).get("pushName"),
            **({"session_exists": True} if include_session else {}),
        }

    async def status_images_available(self) -> bool:
        """Check the known NOWEB Status implementation and the owned session, read-only."""
        server = (await self.request("GET", "server/version", timeout=5)).json()
        version = re.match(
            r"^(\d{4})\.(\d+)\.(\d+)(?:\b|$)", str(server.get("version", ""))
        )
        if not version or tuple(map(int, version.groups())) < (2026, 11, 1):
            return False
        session = (
            await self.request("GET", f"sessions/{self.session}", timeout=5)
        ).json()
        return (
            session.get("engine", server.get("engine")) == "NOWEB"
            and session.get("status") == "WORKING"
        )

    async def send_status_image(
        self, image: bytes, affiliate_url: str, contacts: list[str]
    ):
        """Make one WAHA image Status request; never fall back to all stored contacts."""
        if not contacts:
            raise ValueError("WhatsApp Status requires an explicit audience")
        response = await self.request(
            "POST",
            f"{self.session}/status/image",
            {
                "file": {
                    "mimetype": "image/jpeg",
                    "filename": "oferta.jpg",
                    "data": base64.b64encode(image).decode("ascii"),
                },
                "caption": f"Link de afiliado: {affiliate_url}",
                "contacts": [f"{number}@c.us" for number in contacts],
                "canBeReshared": False,
            },
            timeout=20,
        )
        if not response.is_success:
            return False
        data = response.json()
        if not isinstance(data, dict):
            return False
        key = data.get("key")
        identity = key.get("id") if isinstance(key, dict) else data.get("id")
        return isinstance(identity, str) and bool(identity)

    async def start(self) -> dict:
        """Create or resume this tenant's session without clearing pairing data."""
        path = f"sessions/{self.session}"
        try:
            response = await self.request("GET", path)
        except BotPosterError as exc:
            if exc.status_code != 404:
                raise
            await self.request(
                "POST", "sessions", {"name": self.session, "start": True}
            )
        else:
            state = response.json().get("status")
            if state == "FAILED":
                await self._restart_failed(path)
            elif state == "STOPPED":
                await self.request("POST", f"{path}/start")
        return await self.status()

    async def _restart_failed(self, path: str) -> None:
        """Use WAHA restart, with a non-logout fallback only if unavailable."""
        try:
            await self.request("POST", f"{path}/restart")
        except BotPosterError as exc:
            if exc.status_code not in (404, 405, 501):
                # A timeout or ambiguous failure may already have started recovery.
                raise
            state = (await self.request("GET", path)).json().get("status")
            if state != "FAILED":
                return
            # Only the named stop endpoint is safe: the legacy stop can log out.
            await self.request("POST", f"{path}/stop")
            state = (await self.request("GET", path)).json().get("status")
            if state == "STOPPED":
                await self.request("POST", f"{path}/start")

    async def prepare_repair(self) -> dict:
        """Stop a troubled session without touching its pairing; require a confirmed stop."""
        path = f"sessions/{self.session}"
        state = await self._repair_state(path)
        if state not in (
            "STARTING",
            "FAILED",
            "STOPPED",
        ):
            raise BotPosterError(
                "A conexão mudou. Consulte o status antes de continuar."
            )
        if state != "STOPPED":
            await self.request("POST", f"{path}/stop")
        return await self._require_stopped_for_repair()

    async def _require_stopped_for_repair(self) -> dict:
        # Unlike status(), do not interpret a missing status field as STOPPED.
        if await self._repair_state(f"sessions/{self.session}") != "STOPPED":
            raise BotPosterError(
                "O WhatsApp não confirmou a parada. Consulte o status."
            )
        return {"status": "STOPPED", "name": None, "session_exists": True}

    async def _repair_state(self, path: str) -> str | None:
        response = await self.request("GET", path)
        try:
            return response.json().get("status") if response.is_success else None
        except (ValueError, AttributeError):
            return None

    async def repair(self) -> dict:
        """Clear pairing only after a fresh stopped-state check, then start the same session."""
        await self._require_stopped_for_repair()
        path = f"sessions/{self.session}"
        try:
            # The legacy logout deletes the session and its configuration.
            response = await self.request("POST", f"{path}/logout")
            if not response.is_success or response.json().get("status") != "STOPPED":
                raise ValueError("Logout did not confirm STOPPED")
        except BotPosterError as exc:
            if exc.status_code in (404, 405, 501):
                raise BotPosterError(
                    "Logout não disponível nesta instalação do WAHA. Fale com o administrador."
                ) from exc
            raise BotPosterError(
                "Não foi possível confirmar o logout. Consulte o status antes de tentar novamente."
            ) from exc
        except (httpx.HTTPError, ValueError, AttributeError) as exc:
            raise BotPosterError(
                "Não foi possível confirmar o logout. Consulte o status antes de tentar novamente."
            ) from exc
        try:
            await self.request("POST", f"{path}/start")
            return await self.status()
        except (BotPosterError, httpx.HTTPError, ValueError, AttributeError) as exc:
            raise BotPosterError(
                "Vínculo removido, mas o início não foi confirmado. Consulte o status; se estiver desconectado, use Conectar WhatsApp."
            ) from exc

    async def qr(self) -> str:
        """Return a private QR data URI; do not cache or send it to third parties."""
        response = await self.request("GET", f"{self.session}/auth/qr")
        if not response.headers.get("content-type", "").startswith("image/png"):
            raise BotPosterError("QR ainda não disponível. Aguarde e tente novamente.")
        return "data:image/png;base64," + base64.b64encode(response.content).decode()

    async def groups(self) -> list[dict]:
        """Expose only group IDs and names from the tenant's connected account."""
        if (await self.status())["status"] != "WORKING":
            raise BotPosterError("Conecte seu WhatsApp antes de selecionar grupos.")
        response = await self.request("GET", f"{self.session}/groups")
        data = response.json()
        if isinstance(data, dict):
            data = list(data.values())
        if not isinstance(data, list):
            raise BotPosterError("Não foi possível listar os grupos do WhatsApp.")
        groups = []
        for group in data:
            identity = group.get("id")
            if isinstance(identity, dict):
                identity = identity.get("_serialized")
            if isinstance(identity, str) and GROUP_ID.fullmatch(identity):
                groups.append(
                    {
                        "id": identity,
                        "name": group.get("subject")
                        or group.get("name")
                        or (group.get("groupMetadata") or {}).get("subject")
                        or identity,
                    }
                )
        return groups

    async def verify_group(self, chat_id: str) -> None:
        """Reject arbitrary IDs and groups outside the authenticated account."""
        if not GROUP_ID.fullmatch(chat_id) or not any(
            group["id"] == chat_id for group in await self.groups()
        ):
            raise BotPosterError("Selecione um grupo da sua conta WhatsApp conectada.")
        response = await self.request(
            "GET", f"{self.session}/groups/{quote(chat_id, safe='')}"
        )
        group = response.json()
        group = group.get("groupMetadata") or group
        if group.get("announce") or group.get("isAnnounce"):
            me = (await self.request("GET", f"sessions/{self.session}/me")).json()
            me_id = me.get("id")
            participants = group.get("participants", [])
            if not any(
                (
                    p.get("id", {}).get("_serialized")
                    if isinstance(p.get("id"), dict)
                    else p.get("id")
                )
                == me_id
                and (
                    p.get("isAdmin")
                    or p.get("isSuperAdmin")
                    or p.get("role") in ("admin", "superadmin")
                )
                for p in participants
            ):
                raise BotPosterError(
                    "Sua conta precisa ser administradora para publicar neste grupo."
                )

    async def channels(self) -> list[dict]:
        """List only channels the tenant owns or administers, never followed channels."""
        if (await self.status())["status"] != "WORKING":
            raise BotPosterError("Conecte seu WhatsApp antes de selecionar canais.")
        response = await self.request("GET", f"{self.session}/channels")
        data = response.json()
        if not isinstance(data, list):
            raise BotPosterError("Não foi possível listar canais do WhatsApp.")
        return [
            {"id": channel["id"], "name": channel.get("name") or channel["id"]}
            for channel in data
            if isinstance(channel.get("id"), str)
            and CHANNEL_ID.fullmatch(channel["id"])
            and channel.get("role") in ("OWNER", "ADMIN")
        ]

    async def verify_destination(self, chat_id: str, chat_type: str) -> None:
        """Require group membership or channel publishing role in the tenant account."""
        if chat_type == "group":
            await self.verify_group(chat_id)
        elif chat_type != "channel" or not any(
            channel["id"] == chat_id for channel in await self.channels()
        ):
            raise BotPosterError("Selecione um canal que você administra no WhatsApp.")

    async def disconnect(self) -> None:
        """Remove linked device and session data belonging to this tenant only."""
        try:
            await self.request("DELETE", f"sessions/{self.session}")
        except BotPosterError as exc:
            if exc.status_code != 404:
                raise

    async def send_offer(self, chat_id, text, image_file=None, request_timeout=20):
        """Send an offer with a clickable product preview in the tenant's session.

        Without a link or image, send text with automatic previews. Upstream errors
        propagate without a second send, since delivery may already have occurred.
        """
        if not (GROUP_ID.fullmatch(chat_id) or CHANNEL_ID.fullmatch(chat_id)):
            raise BotPosterError("Destino WhatsApp inválido.")
        text = format_whatsapp_offer(text)
        body = {
            "session": self.session,
            "chatId": chat_id,
            "text": text,
            "linkPreviewHighQuality": True,
        }
        link = re.search(r"https?://[^\s<>]+", text)
        url = link.group().rstrip(".,!?;:") if link else None
        if url:
            # Markdown labels become `label (URL)`; keep balanced URL parentheses.
            while url.endswith(")") and url.count(")") > url.count("("):
                url = url[:-1]
        if image_file and url:
            if image_file.startswith(("https://", "http://")):
                image = {"url": image_file}
            else:
                with open(image_file, "rb") as stream:
                    image = {"data": base64.b64encode(stream.read()).decode()}
            body["preview"] = {
                "url": url,
                # Empty titles can hide the entire card in WhatsApp clients.
                # Keep a nonempty, invisible title without repeating the product.
                "title": "\u200b",
                "description": "",
                "image": image,
            }
            path = "send/link-custom-preview"
        else:
            body["linkPreview"] = True
            path = "sendText"
        return (await self.request("POST", path, body, timeout=request_timeout)).json()
