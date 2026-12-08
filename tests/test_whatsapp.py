"""Tenant isolation, authenticated pairing, and destination delivery routing."""

import base64
import importlib
import time
import unittest
from unittest.mock import AsyncMock, call, patch

import httpx
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from alembic.migration import MigrationContext
from alembic.operations import Operations

from backend.app.core.db.base import Base
from backend.app.core.db.session import get_db
from backend.app.core.whatsapp import WahaClient
from backend.app.main import app
from backend.app.models.user import DestinationChannel
from backend.app.models.whatsapp_connection import WhatsAppConnection
from backend.worker.poster import BotPosterError
from backend.worker.posting_queue import deliver
from tests.auth_fixtures import SQLiteAsyncSession, create_identity


class WhatsAppAPITests(unittest.TestCase):
    def setUp(self):
        self.engine = sa.create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        self.db = SQLiteAsyncSession(self.session)

        async def database():
            yield self.db

        app.dependency_overrides[get_db] = database
        self.client = TestClient(app)
        self.seen = []
        seen = self.seen

        async def request(client, method, path, body=None, timeout=20):
            seen.append((client.session, method, path, body))
            if path.endswith("/auth/qr"):
                return httpx.Response(
                    200, content=b"qr", headers={"content-type": "image/png"}
                )
            if path.endswith("/channels"):
                return httpx.Response(
                    200,
                    json=[
                        {"id": "123@newsletter", "name": "Meu canal", "role": "ADMIN"},
                        {
                            "id": "999@newsletter",
                            "name": "Canal seguido",
                            "role": "SUBSCRIBER",
                        },
                    ],
                )
            if path.endswith("/groups"):
                return httpx.Response(
                    200,
                    json=[
                        {
                            "id": {"_serialized": "123@g.us"},
                            "groupMetadata": {"subject": "Ofertas"},
                        }
                    ],
                )
            if "/groups/" in path:
                return httpx.Response(200, json={"groupMetadata": {"announce": False}})
            return httpx.Response(
                200, json={"status": "WORKING", "me": {"pushName": "Conta"}}
            )

        self.request_patch = patch.object(WahaClient, "request", request)
        self.request_patch.start()
        self.env_patch = patch.dict(
            "os.environ",
            {"WAHA_BASE_URL": "http://waha:3000", "WAHA_API_KEY": "operator-secret"},
        )
        self.env_patch.start()

    def tearDown(self):
        self.request_patch.stop()
        self.env_patch.stop()
        self.client.close()
        app.dependency_overrides.clear()
        self.session.close()
        self.engine.dispose()

    def login(self, email):
        _, login = create_identity(self.session, email)
        headers = {"Authorization": f"Bearer {login.token}"}
        user = self.client.get("/users/me", headers=headers).json()
        return user["id"], headers

    def test_pairing_requires_login_and_scopes_qr_to_session_owner(self):
        self.assertEqual(self.client.get("/users/me/whatsapp/qr").status_code, 401)
        for email in ("first@example.com", "second@example.com"):
            user_id, headers = self.login(email)
            response = self.client.get(
                "/users/me/whatsapp/qr?session=offers-user-999", headers=headers
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(self.seen[-1][0], f"offers-user-{user_id}")
            self.assertEqual(
                response.json()["qr"],
                "data:image/png;base64," + base64.b64encode(b"qr").decode(),
            )
            self.assertNotIn("operator-secret", response.text)

    def test_destination_rejects_groups_outside_account(self):
        _, headers = self.login("user@example.com")
        payload = {
            "chat_id": "999@g.us",
            "platform": "whatsapp",
            "chat_type": "group",
            "enabled": True,
        }
        response = self.client.post(
            "/users/me/destinations", headers=headers, json=payload
        )
        self.assertEqual(response.status_code, 400)
        payload["chat_id"] = "123@g.us"
        response = self.client.post(
            "/users/me/destinations", headers=headers, json=payload
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["platform"], "whatsapp")

    def test_reconnect_failed_owned_account_can_pair_without_changing_destinations(
        self,
    ):
        user_id, headers = self.login("reconnect@example.com")
        _, other_headers = self.login("other@example.com")
        root = "/users/me/whatsapp"
        connection = WhatsAppConnection(
            user_id=user_id, name="Test connection", is_default=False
        )
        self.session.add(connection)
        self.session.flush()
        connection_id = connection.id
        for enabled, chat in ((True, "123@g.us"), (False, "456@g.us")):
            self.session.add(
                DestinationChannel(
                    user_id=user_id,
                    connection_id=connection_id,
                    platform="whatsapp",
                    chat_id=chat,
                    enabled=enabled,
                )
            )
        self.session.commit()
        name = f"offers-user-{user_id}-connection-{connection_id}"
        path = f"sessions/{name}"
        query = f"connection_id={connection_id}&session=offers-user-999"
        with patch.object(
            WahaClient,
            "request",
            side_effect=[
                httpx.Response(200, json={"status": "FAILED"}),
                httpx.Response(201, json={"status": "STARTING"}),
                httpx.Response(200, json={"status": "STARTING"}),
                httpx.Response(200, json={"status": "SCAN_QR_CODE"}),
                httpx.Response(
                    200, content=b"qr", headers={"content-type": "image/png"}
                ),
            ],
        ) as request:
            self.assertEqual(self.client.post(root).status_code, 401)
            self.assertEqual(
                self.client.post(f"{root}?{query}", headers=other_headers).status_code,
                404,
            )
            self.assertEqual(
                self.client.post(f"{root}?{query}", headers=headers).json(),
                {"status": "STARTING", "name": None},
            )
            self.assertEqual(
                self.client.get(f"{root}?{query}", headers=headers).json()["status"],
                "SCAN_QR_CODE",
            )
            qr = self.client.get(f"{root}/qr?{query}", headers=headers)
            self.assertEqual(qr.json(), {"qr": "data:image/png;base64,cXI="})
            self.assertEqual(qr.headers["cache-control"], "no-store")
            self.assertEqual(
                request.await_args_list,
                [
                    call("GET", path),
                    call("POST", f"{path}/restart"),
                    call("GET", path),
                    call("GET", path),
                    call("GET", f"{name}/auth/qr"),
                ],
            )
        self.session.expire_all()
        self.assertEqual(
            {
                row.chat_id: row.enabled
                for row in self.session.query(DestinationChannel).all()
            },
            {"123@g.us": True, "456@g.us": False},
        )

    def test_disconnect_disables_only_owners_whatsapp_destinations(self):
        user_id, headers = self.login("user@example.com")
        other_id, _ = self.login("other@example.com")
        for owner, platform, chat in (
            (user_id, "whatsapp", "123@g.us"),
            (user_id, "telegram", "-100123"),
            (other_id, "whatsapp", "123@g.us"),
        ):
            self.session.add(
                DestinationChannel(
                    user_id=owner, platform=platform, chat_id=chat, enabled=True
                )
            )
        self.session.commit()
        response = self.client.delete("/users/me/whatsapp", headers=headers)
        self.assertEqual(response.status_code, 204)
        self.session.expire_all()
        for row in self.session.query(DestinationChannel).all():
            self.assertEqual(
                row.enabled, not (row.user_id == user_id and row.platform == "whatsapp")
            )
        self.assertEqual(self.seen[-1][2], f"sessions/offers-user-{user_id}")

    def test_confirmed_repair_of_stuck_session_keeps_routing_paused_and_owned(self):
        owner, headers = self.login("repair@example.com")
        other, other_headers = self.login("other@example.com")
        connection = WhatsAppConnection(user_id=owner, name="Test", is_default=False)
        self.session.add(connection)
        self.session.flush()
        selected = connection.id
        destinations = [
            DestinationChannel(
                user_id=user_id,
                connection_id=connection_id,
                platform=platform,
                chat_id=chat_id,
                title=chat_id,
                enabled=True,
            )
            for user_id, connection_id, platform, chat_id in (
                (owner, selected, "whatsapp", "123@g.us"),
                (owner, None, "whatsapp", "456@g.us"),
                (owner, None, "telegram", "-100123"),
                (other, None, "whatsapp", "123@g.us"),
            )
        ]
        self.session.add_all(destinations)
        self.session.commit()
        base = "/users/me/whatsapp"
        query = f"connection_id={selected}"
        root = f"{base}/re-pair?{query}"
        name = f"offers-user-{owner}-connection-{selected}"
        path = f"sessions/{name}"
        prepare = {"step": "prepare", "confirmed": True}
        reset = {"step": "reset", "confirmed": True}
        stopped = httpx.Response(200, json={"status": "STOPPED"})
        starting = httpx.Response(200, json={"status": "STARTING"})
        with patch.object(
            WahaClient,
            "request",
            side_effect=[
                starting,
                stopped,
                stopped,
                stopped,
                stopped,
                starting,
                starting,
                httpx.Response(200, json={"status": "SCAN_QR_CODE"}),
                httpx.Response(
                    200, content=b"qr", headers={"content-type": "image/png"}
                ),
            ],
        ) as request:
            self.assertEqual(self.client.post(root, json=prepare).status_code, 401)
            self.assertEqual(
                self.client.post(root, headers=other_headers, json=reset).status_code,
                404,
            )
            for step in ("prepare", "reset"):
                self.assertEqual(
                    self.client.post(
                        root, headers=headers, json={"step": step, "confirmed": False}
                    ).status_code,
                    422,
                )
            self.assertEqual(
                self.client.post(root, headers=headers, json=reset).status_code, 409
            )
            request.assert_not_awaited()
            prepared = self.client.post(root, headers=headers, json=prepare)
            self.assertEqual(prepared.json()["status"], "STOPPED")
            self.assertEqual(
                request.await_args_list,
                [call("GET", path), call("POST", f"{path}/stop"), call("GET", path)],
            )
            self.session.expire_all()
            self.assertFalse(destinations[0].enabled)
            result = self.client.post(root, headers=headers, json=reset)
            self.assertEqual(result.json()["status"], "STARTING")
            self.assertEqual(result.headers["cache-control"], "no-store")
            self.assertEqual(
                self.client.get(f"{base}?{query}", headers=headers).json()["status"],
                "SCAN_QR_CODE",
            )
            self.assertEqual(
                self.client.get(
                    f"{base}/qr?{query}", headers=other_headers
                ).status_code,
                404,
            )
            qr = self.client.get(f"{base}/qr?{query}", headers=headers)
            self.assertEqual(qr.json(), {"qr": "data:image/png;base64,cXI="})
            self.assertEqual(qr.headers["cache-control"], "no-store")
            self.assertEqual(
                request.await_args_list[3:],
                [
                    call("GET", path),
                    call("POST", f"{path}/logout"),
                    call("POST", f"{path}/start"),
                    call("GET", path),
                    call("GET", path),
                    call("GET", f"{name}/auth/qr"),
                ],
            )
        self.session.expire_all()
        self.assertEqual(
            [row.enabled for row in destinations], [False, True, True, True]
        )
        self.assertEqual(destinations[0].connection_id, selected)
        self.assertEqual(destinations[0].title, "123@g.us")

    def test_only_admin_channels_can_be_selected_and_saved(self):
        user_id, headers = self.login("channels@example.com")
        listed = self.client.get(
            "/users/me/whatsapp/channels?session=offers-user-999", headers=headers
        )
        self.assertEqual(listed.json(), [{"id": "123@newsletter", "name": "Meu canal"}])
        self.assertEqual(self.seen[-1][0], f"offers-user-{user_id}")
        payload = {
            "platform": "whatsapp",
            "chat_type": "channel",
            "chat_id": "999@newsletter",
        }
        self.assertEqual(
            self.client.post(
                "/users/me/destinations", headers=headers, json=payload
            ).status_code,
            400,
        )
        payload["chat_id"] = "123@newsletter"
        response = self.client.post(
            "/users/me/destinations", headers=headers, json=payload
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["chat_type"], "channel")

    def test_reject_mismatched_whatsapp_destination_type(self):
        _, headers = self.login("types@example.com")
        for chat, kind, platform in (
            ("123@newsletter", "group", "whatsapp"),
            ("123@g.us", "channel", "whatsapp"),
            ("123@newsletter", "channel", "telegram"),
        ):
            response = self.client.post(
                "/users/me/destinations",
                headers=headers,
                json={"chat_id": chat, "chat_type": kind, "platform": platform},
            )
            self.assertEqual(response.status_code, 422)


class WhatsAppLifecycleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        env = patch.dict(
            "os.environ", {"WAHA_BASE_URL": "http://waha", "WAHA_API_KEY": "test"}
        )
        env.start()
        self.addCleanup(env.stop)
        self.client = WahaClient(7)
        self.path = "sessions/offers-user-7"

    async def test_repair_refuses_recovered_unconfirmed_and_missing_sessions(self):
        for operation in (self.client.prepare_repair, self.client.repair):
            for result in (
                httpx.Response(200, json={"status": "WORKING"}),
                httpx.Response(200, json={"status": "SCAN_QR_CODE"}),
                httpx.Response(200, json={}),
                BotPosterError("Session missing", status_code=404),
            ):
                with self.subTest(operation=operation.__name__, result=result):
                    self.client.request = AsyncMock(side_effect=[result])
                    with self.assertRaises(BotPosterError):
                        await operation()
                    self.client.request.assert_awaited_once_with("GET", self.path)

    async def test_prepare_on_failed_never_logs_out_if_stop_is_unconfirmed(self):
        failed = httpx.Response(200, json={"status": "FAILED"})
        self.client.request = AsyncMock(
            side_effect=[failed, httpx.Response(204), failed]
        )
        with self.assertRaisesRegex(BotPosterError, "não confirmou a parada"):
            await self.client.prepare_repair()
        self.assertEqual(
            self.client.request.await_args_list,
            [
                call("GET", self.path),
                call("POST", f"{self.path}/stop"),
                call("GET", self.path),
            ],
        )

    async def test_repair_does_not_start_or_fall_back_after_unconfirmed_logout(self):
        for logout_result in (
            BotPosterError("Unsupported", status_code=405),
            httpx.ReadTimeout("Uncertain outcome"),
            httpx.Response(201, json={"status": "STARTING"}),
            httpx.Response(204),
        ):
            with self.subTest(logout_result=logout_result):
                self.client.request = AsyncMock(
                    side_effect=[
                        httpx.Response(200, json={"status": "STOPPED"}),
                        logout_result,
                    ]
                )
                with self.assertRaises(BotPosterError):
                    await self.client.repair()
                self.assertEqual(
                    self.client.request.await_args_list,
                    [call("GET", self.path), call("POST", f"{self.path}/logout")],
                )

    async def test_connect_does_not_mutate_running_or_pairing_sessions(self):
        for status in (
            "WORKING",
            "STARTING",
            "SCAN_QR_CODE",
            "PASSKEY_REQUIRED",
            "PASSKEY_CONFIRMATION_REQUIRED",
            "UNKNOWN",
        ):
            with self.subTest(status=status):
                self.client.request = AsyncMock(
                    return_value=httpx.Response(200, json={"status": status})
                )
                self.assertEqual((await self.client.start())["status"], status)
                self.assertTrue(
                    all(
                        args == call("GET", self.path)
                        for args in self.client.request.await_args_list
                    )
                )

    async def test_unavailable_restart_stops_failed_session_before_starting_it(self):
        pending = httpx.Response(200, json={"status": "STARTING"})
        failed = httpx.Response(200, json={"status": "FAILED"})
        stopped = httpx.Response(200, json={"status": "STOPPED"})
        self.client.request = AsyncMock(
            side_effect=[
                failed,
                BotPosterError("Unsupported route", status_code=405),
                failed,
                stopped,
                stopped,
                pending,
                httpx.Response(200, json={"status": "WORKING"}),
            ]
        )
        self.assertEqual((await self.client.start())["status"], "WORKING")
        self.assertEqual(
            self.client.request.await_args_list,
            [
                call("GET", self.path),
                call("POST", f"{self.path}/restart"),
                call("GET", self.path),
                call("POST", f"{self.path}/stop"),
                call("GET", self.path),
                call("POST", f"{self.path}/start"),
                call("GET", self.path),
            ],
        )

    async def test_unavailable_restart_does_not_stop_session_that_recovered(self):
        working = httpx.Response(200, json={"status": "WORKING"})
        self.client.request = AsyncMock(
            side_effect=[
                httpx.Response(200, json={"status": "FAILED"}),
                BotPosterError("Unsupported route", status_code=404),
                working,
                working,
            ]
        )
        self.assertEqual((await self.client.start())["status"], "WORKING")
        self.assertEqual(
            [
                args
                for args in self.client.request.await_args_list
                if args.args[0] == "POST"
            ],
            [call("POST", f"{self.path}/restart")],
        )

    async def test_fallback_does_not_start_if_stop_cannot_be_confirmed(self):
        failed = httpx.Response(200, json={"status": "FAILED"})
        self.client.request = AsyncMock(
            side_effect=[
                failed,
                BotPosterError("Unsupported route", status_code=501),
                failed,
                httpx.Response(204),
                failed,
                failed,
            ]
        )
        self.assertEqual((await self.client.start())["status"], "FAILED")
        self.assertNotIn(
            call("POST", f"{self.path}/start"), self.client.request.await_args_list
        )

    async def test_ambiguous_restart_error_is_not_retried(self):
        for error in (
            httpx.ReadTimeout("Restart timed out"),
            BotPosterError("Unavailable", status_code=503),
        ):
            with self.subTest(error=error):
                self.client.request = AsyncMock(
                    side_effect=[
                        httpx.Response(200, json={"status": "FAILED"}),
                        error,
                    ]
                )
                with self.assertRaises(type(error)):
                    await self.client.start()
                self.assertEqual(
                    self.client.request.await_args_list,
                    [
                        call("GET", self.path),
                        call("POST", f"{self.path}/restart"),
                    ],
                )


class WhatsAppDeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_channel_preview_targets_newsletter_in_tenants_session(self):
        client = WahaClient(7)
        client.request = AsyncMock(
            return_value=httpx.Response(200, json={"id": "sent"})
        )
        await client.send_offer(
            "123@newsletter",
            "Oferta\nhttps://shop.example/item?tag=affiliate",
            image_file="https://example.com/image.webp",
        )
        _, endpoint, payload = client.request.call_args.args
        self.assertEqual(endpoint, "send/link-custom-preview")
        self.assertEqual(payload["chatId"], "123@newsletter")
        self.assertEqual(payload["session"], "offers-user-7")
        self.assertEqual(
            payload["preview"]["image"], {"url": "https://example.com/image.webp"}
        )
        self.assertEqual(
            payload["preview"]["url"], "https://shop.example/item?tag=affiliate"
        )

    async def test_whatsapp_delivery_never_uses_telegram_token(self):
        with (
            patch.object(WahaClient, "send_offer", new_callable=AsyncMock) as send,
            patch("backend.worker.posting_queue.BotPoster") as telegram,
        ):
            await deliver(
                "123@g.us",
                "Oferta",
                time.time() + 60,
                None,
                None,
                None,
                user_id=7,
                platform="whatsapp",
            )
        telegram.assert_not_called()
        send.assert_awaited_once()
        self.assertEqual(send.call_args.args, ("123@g.us", "Oferta"))

    async def test_restricted_group_requires_admin(self):
        client = WahaClient(7)
        client.groups = AsyncMock(return_value=[{"id": "123@g.us", "name": "Ofertas"}])
        client.request = AsyncMock(
            side_effect=[
                httpx.Response(
                    200,
                    json={
                        "groupMetadata": {
                            "announce": True,
                            "participants": [{"id": "1@c.us", "isAdmin": False}],
                        }
                    },
                ),
                httpx.Response(200, json={"id": "1@c.us"}),
            ]
        )
        with self.assertRaises(BotPosterError):
            await client.verify_group("123@g.us")

    async def test_preview_uses_tenant_session_without_exposing_operator_key(self):
        client = WahaClient(7)
        client.request = AsyncMock(
            return_value=httpx.Response(200, json={"id": "sent"})
        )
        await client.send_offer(
            "123@g.us",
            "Oferta\nhttps://shop.example/item",
            image_file="https://example.com/photo.jpg",
        )
        _, endpoint, payload = client.request.call_args.args
        self.assertEqual(endpoint, "send/link-custom-preview")
        self.assertEqual(payload["session"], "offers-user-7")
        self.assertEqual(payload["text"], "Oferta\nhttps://shop.example/item")
        self.assertNotIn("api_key", payload)


class WhatsAppMigrationTests(unittest.TestCase):
    def test_existing_destinations_remain_telegram(self):
        engine = sa.create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        migration = importlib.import_module(
            "backend.alembic.versions.0009_whatsapp_destinations"
        )
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE destination_channels (id INTEGER PRIMARY KEY, chat_id TEXT)"
            )
            connection.exec_driver_sql(
                "INSERT INTO destination_channels (chat_id) VALUES ('-100123')"
            )
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
            self.assertEqual(
                connection.exec_driver_sql(
                    "SELECT chat_id, platform FROM destination_channels"
                ).one(),
                ("-100123", "telegram"),
            )
