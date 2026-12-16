"""Offline Status contract, image rendering, and transactional admission tests."""

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import importlib
from io import BytesIO
import os
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
import httpx
from PIL import Image
import psycopg
from psycopg import sql
import sqlalchemy as sa
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.db.base import Base
from backend.app.core.db.session import get_db
from backend.app.core.whatsapp import WahaClient
from backend.app.main import app
from backend.app.models import load_models
from backend.app.models.user import User
from backend.app.models.whatsapp_connection import WhatsAppConnection
from backend.app.models.whatsapp_status import WhatsAppStatusFeed
from backend.app.schemas.whatsapp_policy import WhatsAppPolicy
from backend.app.schemas.whatsapp_status import STATUS_CHAT, StatusSettings
from backend.worker import manual_whatsapp_status as manual, whatsapp_status as worker
from backend.worker.poster import BotPosterError
from backend.worker.status_image import safe_image_url
from backend.worker import status_image_edits as art
from backend.worker.whatsapp_delivery import current_send_slot
from tests.auth_fixtures import SQLiteAsyncSession, create_identity


def product_image():
    buf = BytesIO()
    Image.new("RGB", (640, 300), "red").save(buf, "PNG")
    return buf.getvalue()


def mock_card():
    buf = BytesIO()
    Image.new("RGB", art.SIZE).save(buf, "JPEG")
    return buf.getvalue()


class ImageAndScheduleTests(unittest.TestCase):
    def test_edit_request(self):
        import json

        async def handler(req):
            self.assertEqual(req.url.path, "/v1/images/edits")
            self.assertEqual(req.content.count(b'name="image[]"'), 2)
            for expected in [
                "background.png",
                "product.png",
                "Produto",
                "R$ 12,00",
                "OFERTA10",
                "864x1536",
            ]:
                self.assertIn(expected.encode(), req.content)
            data = json.dumps(
                {"data": [{"b64_json": base64.b64encode(mock_card()).decode()}]}
            )
            return httpx.Response(200, stream=httpx.ByteStream(data.encode()))

        self.assertIsNone(art._reference(b"bogus"))
        self.assertNotIn('"cupom":', art._prompt(dict(title="Teste", price="R$ 5")))
        prompt = art._prompt(dict(title="Produto", price="R$ 12,00", coupon="OFERTA10"))
        card = asyncio.run(
            art.request_edit(
                "test",
                art._background(),
                product_image(),
                prompt,
                transport=httpx.MockTransport(handler),
            )
        )
        self.assertEqual(card, mock_card())

    def test_remote_media_is_limited_to_known_https_endpoints(self):
        self.assertTrue(safe_image_url("https://http2.mlstatic.com/photo.jpg"))
        for uri in (
            "http://http2.mlstatic.com/photo.jpg",
            "https://mlstatic.com.evil.test/image.jpg",
            "https://mlstatic.com@127.0.0.1/test.jpg",
            "https://mlstatic.com:8080/image.jpg",
        ):
            self.assertFalse(safe_image_url(uri))

    def test_schedule_respects_timezone_spacing_and_local_daily_cap(self):
        now = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)
        policy = WhatsAppPolicy(
            posting_timezone="America/Sao_Paulo", start_hour_utc=8, end_hour_utc=22
        )
        self.assertFalse(worker.schedule_open(now - timedelta(hours=2), policy, 2, []))
        self.assertTrue(worker.schedule_open(now, policy, 2, []))
        self.assertFalse(
            worker.schedule_open(now, policy, 2, [now - timedelta(hours=6)])
        )
        self.assertTrue(
            worker.schedule_open(now, policy, 2, [now - timedelta(hours=7)])
        )
        late = now + timedelta(hours=12)
        self.assertFalse(
            worker.schedule_open(late, policy, 2, [now - timedelta(hours=1), now])
        )
        self.assertTrue(
            worker.schedule_open(late, policy, 2, [now - timedelta(hours=10), now])
        )


class StatusWahaTests(unittest.IsolatedAsyncioTestCase):
    async def test_capability_and_exact_scoped_image_payload(self):
        client = WahaClient(7, 12)
        with patch.object(
            client,
            "request",
            new=AsyncMock(
                side_effect=[
                    httpx.Response(
                        200,
                        json={
                            "version": "2026.11.1",
                            "engine": "NOWEB",
                            "tier": "CORE",
                        },
                    ),
                    httpx.Response(200, json={"status": "WORKING"}),
                    httpx.Response(201, json={"key": {"id": "test-id"}}),
                ]
            ),
        ) as request:
            self.assertTrue(await client.status_images_available())
            self.assertTrue(
                await client.send_status_image(
                    b"jpeg", "https://shop.test/item?tag=owner&sku=2", ["5511999999999"]
                )
            )
            self.assertEqual(
                request.await_args_list[1].args,
                ("GET", "sessions/offers-user-7-connection-12"),
            )
            method, path, body = request.await_args.args
            self.assertEqual(
                (method, path), ("POST", "offers-user-7-connection-12/status/image")
            )
            self.assertEqual(body["file"]["mimetype"], "image/jpeg")
            self.assertEqual(base64.b64decode(body["file"]["data"]), b"jpeg")
            self.assertEqual(
                body["caption"],
                "Link de afiliado: https://shop.test/item?tag=owner&sku=2",
            )
            self.assertEqual(body["contacts"], ["5511999999999@c.us"])
            self.assertFalse(body["canBeReshared"])
            with self.assertRaises(ValueError):
                await client.send_status_image(b"jpeg", "https://shop.test", [])
            self.assertEqual(request.await_count, 3)

    async def test_retry_only_for_definite_non_delivery(self):
        now = datetime.now(timezone.utc)
        settings = StatusSettings(
            connection_id=1, enabled=True, contacts=["5511999999999"]
        )
        for error, attempt, expected in (
            (httpx.ReadTimeout("ambiguous"), 1, "uncertain"),
            (BotPosterError("upstream", status_code=500), 1, "uncertain"),
            (httpx.ConnectError("no connection"), 1, "retrying"),
            (httpx.ConnectError("no connection"), 3, "failed"),
            (
                BotPosterError("rate limit", status_code=429, retry_after=700),
                1,
                "failed",
            ),
            (
                BotPosterError("rate limit", status_code=429, retry_after=90),
                1,
                "retrying",
            ),
        ):
            with (
                self.subTest(error=error, attempt=attempt),
                patch.object(worker, "_finish") as finish,
                patch.object(worker, "record_outcome") as outcome,
            ):
                client = WahaClient(1)
                with patch.object(
                    client, "send_status_image", new=AsyncMock(side_effect=error)
                ) as send:
                    await worker.send_reserved(
                        client,
                        settings,
                        "id",
                        b"jpeg",
                        "https://shop.test",
                        now + timedelta(minutes=5),
                        attempt,
                        1,
                    )
                    send.assert_awaited_once()
                self.assertEqual(finish.call_args.args[1], expected)
                self.assertEqual(
                    outcome.call_args.args[3], getattr(error, "retry_after", None)
                )


class StatusAPITests(unittest.TestCase):
    def setUp(self):
        load_models()
        engine = sa.create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        Base.metadata.create_all(engine)
        self.addCleanup(engine.dispose)
        session = Session(engine)
        self.addCleanup(session.close)

        async def database():
            yield SQLiteAsyncSession(session)

        app.dependency_overrides[get_db] = database
        self.addCleanup(app.dependency_overrides.clear)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.headers = []
        for number in (1, 2):
            _, login = create_identity(session, f"owner{number}@example.com")
            headers = {"Authorization": f"Bearer {login.token}"}
            user_id = self.client.get("/users/me", headers=headers).json()["id"]
            session.add(
                WhatsAppConnection(
                    id=number, user_id=user_id, name="Primary", is_default=True
                )
            )
            session.commit()
            self.headers.append(headers)

    def test_default_off_opt_in_isolation_and_disconnect(self):
        route = "/users/me/whatsapp/status-feed"
        owner, other = self.headers
        self.assertEqual(self.client.get(route).status_code, 401)
        result = self.client.get(route, headers=owner)
        self.assertFalse(result.json()["settings"]["enabled"])
        self.assertEqual(result.headers["cache-control"], "no-store")
        body = {
            "enabled": True,
            "daily_limit": 10,
            "connection_id": 1,
            "contacts": ["5511999999999"],
            "coupon_only": True,
        }
        with patch.object(
            WahaClient, "status_images_available", new=AsyncMock(return_value=False)
        ) as preflight:
            self.assertEqual(
                self.client.put(
                    route, headers=owner, json={**body, "daily_limit": 11}
                ).status_code,
                422,
            )
            self.assertEqual(
                self.client.put(
                    route, headers=owner, json={**body, "contacts": []}
                ).status_code,
                422,
            )
            self.assertEqual(
                self.client.put(route, headers=other, json=body).status_code, 404
            )
            preflight.assert_not_called()
            self.assertEqual(
                self.client.put(route, headers=owner, json=body).status_code, 409
            )
            preflight.return_value = True
            saved = self.client.put(route, headers=owner, json=body)
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertTrue(saved.json()["enabled"])
        self.assertEqual(
            self.client.get(route, headers=other).json()["settings"]["contacts"], []
        )
        with patch.object(WahaClient, "disconnect", new=AsyncMock()):
            self.assertEqual(
                self.client.delete(
                    "/users/me/whatsapp?connection_id=1", headers=owner
                ).status_code,
                204,
            )
        self.assertFalse(
            self.client.get(route, headers=owner).json()["settings"]["enabled"]
        )

    def test_art_access(self):
        from cryptography.fernet import Fernet

        with patch.dict(
            os.environ, CREDENTIALS_ENCRYPTION_KEY=Fernet.generate_key().decode()
        ):
            route = "/users/me/whatsapp/status-art"
            body = dict(
                api_key="sk-" + "x" * 30, accept_charges=True, allow_automatic=False
            )
            result = self.client.put(route, headers=self.headers[0], json=body)
            self.assertEqual(result.json(), {"configured": True, "automatic": False})
            for i in range(2):
                feed = self.client.get(
                    "/users/me/whatsapp/status-feed", headers=self.headers[i]
                )
                self.assertNotIn(body["api_key"], feed.text)
                self.assertEqual(feed.json()["art"]["configured"], i == 0)
            body["accept_charges"] = False
            self.assertFalse(
                self.client.put(route, headers=self.headers[0], json=body).json()[
                    "configured"
                ]
            )

    def test_dashboard_routes_require_auth_and_explicit_confirmation(self):
        route = "/users/me/whatsapp/status-publications/source"
        owner = self.headers[0]
        self.assertEqual(self.client.post(f"{route}/preview").status_code, 401)
        self.assertEqual(
            self.client.post(route, json={"fingerprint": "a" * 64}).status_code, 401
        )
        with patch(
            "backend.app.api.v1.endpoints.whatsapp.publish_manual_status",
            new_callable=AsyncMock,
        ) as publish:
            for body in ({}, {"fingerprint": "a" * 64, "contacts": ["5511999999999"]}):
                self.assertEqual(
                    self.client.post(route, headers=owner, json=body).status_code, 422
                )
            publish.assert_not_awaited()


@unittest.skipUnless(
    os.getenv("WAHA_POLICY_TEST_DATABASE_URL"), "Disposable PostgreSQL URL not supplied"
)
class StatusPostgresTests(unittest.TestCase):
    def setUp(self):
        self.url = os.environ["WAHA_POLICY_TEST_DATABASE_URL"]
        self.schema = "status_test_" + uuid4().hex
        with psycopg.connect(self.url) as conn:
            conn.execute(
                sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema))
            )
        self.addCleanup(self.drop_schema)
        engine = sa.create_engine(
            sa.engine.make_url(self.url).set(drivername="postgresql+psycopg"),
            connect_args={"options": f"-csearch_path={self.schema}"},
        )
        self.addCleanup(engine.dispose)
        load_models()
        Base.metadata.create_all(engine)
        migration = importlib.import_module(
            "backend.alembic.versions.0031_whatsapp_status"
        )
        with (
            engine.begin() as conn,
            Operations.context(MigrationContext.configure(conn)),
        ):
            migration.downgrade()
            migration.upgrade()
            importlib.import_module(
                "backend.alembic.versions.0032_status_image_edits"
            ).upgrade()
        self.feed = StatusSettings(
            connection_id=11,
            enabled=True,
            contacts=["5511999999999"],
            categories=["tech"],
        )
        with Session(engine) as db:
            db.add_all(
                User(id=user, email=f"user{user}@status.test") for user in (1, 2)
            )
            db.flush()
            db.add(WhatsAppConnection(id=11, user_id=1, is_default=True, name="Main"))
            db.flush()
            db.add(
                WhatsAppStatusFeed(
                    user_id=1,
                    connection_id=11,
                    enabled=True,
                    settings=self.feed.model_dump(exclude={"connection_id", "enabled"}),
                )
            )
            db.commit()
        self.now = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)
        self.edit = AsyncMock(return_value=mock_card())
        for patcher in (
            patch.object(art, "connect", self.connection),
            patch.object(art, "_now", lambda: self.now),
            patch.object(art, "_owner_key", return_value="mock"),
            patch.object(art, "request_edit", self.edit),
            patch.object(worker, "connect", self.connection),
            patch.object(worker, "_now", lambda: self.now),
            patch.object(manual, "connect", self.connection),
            patch.object(manual, "_now", lambda: self.now),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def connection(self):
        return psycopg.connect(self.url, options=f"-csearch_path={self.schema}")

    def drop_schema(self):
        with psycopg.connect(self.url) as conn:
            conn.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(self.schema))
            )

    def capture(self, index, *, age=0, user=1, product=None, category="tech"):
        worker.capture_candidate(
            user,
            {
                "identity": str(index),
                "product_key": product or f"product-{index}",
                "title": f"Offer {index}",
                "price": "10",
                "advertised_price": "R$ 10",
                "affiliate_url": "https://example.test/buy?aff=owner",
                "category": category,
            },
            "formatted promotion",
            (self.now - timedelta(seconds=age)).timestamp(),
            None,
            "https://http2.mlstatic.com/product.jpg",
        )

    def test_selection_expiry_opt_in_and_concurrent_reservation(self):
        for index in range(8):
            self.capture(index, age=60 - index)
        self.capture(8, age=30, product="product-7")
        self.capture(9, age=600)
        self.capture(10, category="home")
        self.capture(11, user=2)
        feed, options = worker._options(1)
        self.assertEqual(
            [r[1]["title"] for r in options],
            ["Offer 8", "Offer 6", "Offer 5", "Offer 4", "Offer 3"],
        )
        self.assertEqual(worker._options(2), (None, []))
        identity = options[0][0]
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(
                pool.map(lambda _: worker.reserve(1, feed, identity), range(4))
            )
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertIsNone(worker.reserve(1, feed, options[1][0]))
        with self.connection() as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT chat_id,attempts,status FROM promotion_deliveries"
                ).fetchall(),
                [(STATUS_CHAT, 1, "sending")],
            )
            self.assertEqual(
                conn.execute("SELECT count(*) FROM whatsapp_send_attempts").fetchone()[
                    0
                ],
                1,
            )
            _, reason = current_send_slot(
                conn,
                1,
                "123@newsletter",
                11,
                True,
                "group",
                WhatsAppPolicy(),
                self.now + timedelta(seconds=21),
                self.now,
            )
            self.assertEqual(reason, "whatsapp_in_flight")
            conn.execute(
                "UPDATE whatsapp_status_feeds SET enabled=false WHERE user_id=1"
            )
        self.assertIsNone(worker.reserve(1, feed, options[1][0]))

    def test_retry_uses_original_audit_and_deadline(self):
        self.capture(1)
        feed, rows = worker._options(1)
        identity = rows[0][0]
        expiry, _ = worker.reserve(1, feed, identity)
        with self.connection() as conn:
            conn.execute(
                "UPDATE promotion_deliveries SET status='retrying',updated_at=%s WHERE id=%s",
                (self.now, identity),
            )
        self.now += timedelta(seconds=46)
        self.assertEqual(worker.reserve(1, feed, identity), (expiry, 2))
        with self.connection() as conn:
            conn.execute(
                "UPDATE promotion_deliveries SET status='retrying' WHERE id=%s",
                (identity,),
            )
        self.now = expiry - timedelta(seconds=25)
        self.assertIsNone(worker.reserve(1, feed, identity))

    def dashboard_offer(self, *, index=1, candidate=True):
        self.capture(index)
        with self.connection() as conn:
            identity, key, source = conn.execute(
                "SELECT id,dedup_key,source_at FROM whatsapp_status_candidates WHERE user_id=1 ORDER BY source_at DESC LIMIT 1"
            ).fetchone()
            delivery = f"dashboard-{index}"
            conn.execute(
                """INSERT INTO promotion_deliveries
                (id,user_id,chat_id,status,title,price,coupon,affiliate_url,source_at,expires_at,dedup_key,
                 image_url,created_at,updated_at)
                VALUES (%s,1,'-100','sent','Dashboard offer','R$ 10','SAVE10',
                 'https://example.test/buy?aff=owner',%s,%s,%s,'http://127.0.0.1/private',%s,%s)""",
                (
                    delivery,
                    source,
                    source + timedelta(minutes=10),
                    key,
                    self.now,
                    self.now,
                ),
            )
            if candidate:
                conn.execute(
                    "UPDATE whatsapp_status_candidates SET image=%s WHERE id=%s",
                    (product_image(), identity),
                )
            else:
                conn.execute(
                    "DELETE FROM whatsapp_status_candidates WHERE id=%s", (identity,)
                )
                conn.execute(
                    "INSERT INTO storefront_thumbnails (delivery_id,body,expires_at) VALUES (%s,%s,%s)",
                    (delivery, product_image(), self.now + timedelta(minutes=10)),
                )
        return delivery, identity, key

    def test_manual_preview_and_one_write_use_saved_session_and_audience_even_with_auto_off(
        self,
    ):
        delivery, _, key = self.dashboard_offer(candidate=False)
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO whatsapp_connections (id,user_id,name,is_default) VALUES (12,1,'Secondary',false)"
            )
            conn.execute(
                "UPDATE whatsapp_status_feeds SET enabled=false, connection_id=12 WHERE user_id=1"
            )
        with (
            patch.object(
                WahaClient,
                "status_images_available",
                new_callable=AsyncMock,
                return_value=True,
            ) as preflight,
            patch.object(WahaClient, "send_status_image", autospec=True) as send,
            patch.object(worker, "record_outcome"),
            patch.object(art, "download_image", new_callable=AsyncMock) as download,
        ):
            send.side_effect = httpx.ConnectError("definite setup failure")
            preview = asyncio.run(manual.preview_status(1, delivery))
            preflight.assert_not_awaited()
            send.assert_not_awaited()
            with Image.open(BytesIO(preview.card)) as card:
                self.assertEqual((card.format, card.size), ("JPEG", art.SIZE))
            self.assertEqual(preview.account, "Secondary")
            result = asyncio.run(
                manual.publish_manual_status(
                    1, delivery, preview.fingerprint(1, delivery)
                )
            )
            self.assertEqual(result["status"], "failed")
            self.assertEqual(
                send.await_args.args[0].session, "offers-user-1-connection-12"
            )
            self.assertEqual(
                send.await_args.args[1:],
                (
                    preview.card,
                    "https://example.test/buy?aff=owner",
                    self.feed.contacts,
                ),
            )
            with self.assertRaisesRegex(manual.StatusPublicationError, "Já existe"):
                asyncio.run(
                    manual.publish_manual_status(
                        1, delivery, preview.fingerprint(1, delivery)
                    )
                )
            send.assert_awaited_once()
            self.edit.assert_awaited_once()
            download.assert_not_awaited()
        with self.connection() as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT status,manual,dedup_key,connection_id,attempts FROM promotion_deliveries WHERE id=%s",
                    (result["id"],),
                ).fetchone(),
                ("failed", True, key, 12, 1),
            )

    def test_foreign_offer_stale_preview_and_expiry_are_rejected(self):
        delivery, _, _ = self.dashboard_offer()
        with patch.object(
            WahaClient, "status_images_available", new_callable=AsyncMock
        ) as preflight:
            with self.assertRaises(manual.StatusPublicationError) as error:
                asyncio.run(manual.preview_status(2, delivery))
            self.assertEqual(error.exception.status_code, 404)
            preview = asyncio.run(manual.preview_status(1, delivery))
            with self.connection() as conn:
                conn.execute(
                    """UPDATE whatsapp_status_feeds SET settings=jsonb_set(settings,'{contacts}','["5511888888888"]') WHERE user_id=1"""
                )
            with self.assertRaisesRegex(
                manual.StatusPublicationError, "ou audiência atual"
            ):
                asyncio.run(
                    manual.publish_manual_status(
                        1, delivery, preview.fingerprint(1, delivery)
                    )
                )
            self.now = preview.source.expires_at - worker.SEND_BUDGET
            with self.assertRaisesRegex(manual.StatusPublicationError, "expirou"):
                asyncio.run(
                    manual.publish_manual_status(
                        1, delivery, preview.fingerprint(1, delivery)
                    )
                )
            preflight.assert_not_awaited()

    def test_manual_and_automatic_share_dedup_under_concurrency(self):
        delivery, automatic_id, key = self.dashboard_offer()
        preview = asyncio.run(manual.preview_status(1, delivery))

        def claim_manual():
            try:
                return manual.reserve_manual_status(1, delivery, preview)
            except manual.StatusPublicationError as exc:
                self.assertIn("Já existe", str(exc))
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            auto = pool.submit(worker.reserve, 1, self.feed, automatic_id)
            one_off = pool.submit(claim_manual)
            self.assertEqual(
                sum(result is not None for result in (auto.result(), one_off.result())),
                1,
            )
        with self.connection() as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT dedup_key,status FROM promotion_deliveries WHERE chat_id=%s",
                    (STATUS_CHAT,),
                ).fetchall(),
                [(key, "sending")],
            )

    def test_manual_cannot_bypass_account_or_status_spacing(self):
        delivery, _, _ = self.dashboard_offer()
        preview = asyncio.run(manual.preview_status(1, delivery))
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO whatsapp_send_attempts (user_id,chat_id,attempted_at,connection_id) VALUES (1,'123@g.us',%s,11)",
                (self.now,),
            )
        with self.assertRaisesRegex(manual.StatusPublicationError, "intervalo"):
            manual.reserve_manual_status(1, delivery, preview)
        with self.connection() as conn:
            conn.execute("DELETE FROM whatsapp_send_attempts")
            conn.execute(
                "INSERT INTO promotion_deliveries (id,user_id,chat_id,status,expires_at,created_at,updated_at) VALUES ('recent',1,%s,'sent',%s,%s,%s)",
                (
                    STATUS_CHAT,
                    self.now,
                    self.now - timedelta(hours=1),
                    self.now - timedelta(hours=1),
                ),
            )
        with self.assertRaisesRegex(manual.StatusPublicationError, "próximo dia"):
            manual.reserve_manual_status(1, delivery, preview)
