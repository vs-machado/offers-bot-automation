from datetime import datetime, timedelta, timezone
import hmac
import os
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.api.v1.endpoints.whatsapp_source import router
from backend.app.core.whatsapp_source import record_event, remember_telegram, report_for
from backend.app.models.whatsapp_source import WhatsAppSource
from backend.worker.whatsapp_source import process_event
from backend.worker.posting_queue import post_promotion
from offers_bot.parser import Offer


def event(now, *, message_id="first", url_suffix="", **updates):
    return {
        "event": "message",
        "session": "offers-user-7",
        "payload": {
            "id": message_id,
            "from": "123@g.us",
            "fromMe": False,
            "timestamp": int(now.timestamp()),
            "body": f"Air fryer Philco 4 litros\nR$ 199,90\nhttps://shopee.com.br/product/123/456{url_suffix}",
            **updates,
        },
    }


def parsed_offer(url, price="R$ 199,90"):
    return Offer(
        "Air fryer Philco",
        url,
        "Air fryer Philco",
        price,
        None,
        None,
        None,
        None,
        False,
        platform="shopee",
    )


class WhatsAppSourceTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.source = WhatsAppSource(
            enabled_at=self.now - timedelta(minutes=1),
            reports=[],
            telegram_seen=[],
            connection_id=1,
            group_id="123@g.us",
            revision="current",
            mode="debug",
            allowed_terms=[],
            blocked_terms=[],
        )
        self.db = AsyncMock()
        self.db.execute.return_value = Mock()
        self.db.execute.return_value.one_or_none.return_value = (
            self.source,
            Mock(id=1, is_default=True),
        )

    async def test_incoming_link_thumbnail_is_queued_without_attachment(self):
        await record_event(
            self.db,
            event(
                self.now,
                _data={
                    "message": {
                        "extendedTextMessage": {
                            "jpegThumbnail": {
                                "type": "Buffer",
                                "data": [255, 216, 255, 217],
                            },
                        }
                    }
                },
            ),
            self.now,
        )
        statement = self.db.execute.await_args.args[0]
        self.assertEqual(
            statement.compile().params["media_path"],
            "data:image/jpeg;base64,/9j/2Q==",
        )

    async def test_incoming_offer_is_queued_with_conflict_handling(self):
        await record_event(self.db, event(self.now), self.now)
        statement = self.db.execute.await_args.args[0]
        self.assertIn("ON CONFLICT DO NOTHING", str(statement))
        self.assertEqual(statement.compile().params["group_id"], "123@g.us")
        self.db.commit.assert_awaited_once()

    async def test_same_product_from_whatsapp_and_telegram_in_both_orders(self):
        self.db.scalars.return_value = Mock()
        self.db.scalars.return_value.all.return_value = [self.source]
        whatsapp = parsed_offer("https://shopee.com.br/product/123/456?utm_source=wa")
        telegram = parsed_offer("https://shopee.com.br/product/123/456?utm_source=tg")
        self.source.reports = [
            {
                "observed_at": self.now.isoformat(),
                **report_for(self.source, [whatsapp], True, self.now),
            }
        ]
        self.assertEqual(self.source.reports[0]["decision"], "eligible")
        await remember_telegram(self.db, 7, [telegram], self.now)
        self.assertEqual(self.source.reports[0]["decision"], "duplicate_telegram")
        self.assertEqual(
            report_for(self.source, [whatsapp], True, self.now)["decision"],
            "duplicate_telegram",
        )
        self.assertEqual(
            report_for(self.source, [whatsapp], False, self.now)["decision"],
            "source_terms",
        )
        different_price = parsed_offer(whatsapp.url, price="R$ 209,90")
        self.assertEqual(
            report_for(self.source, [different_price], True, self.now)["decision"],
            "eligible",
        )

    async def test_only_publish_mode_calls_the_shared_delivery_pipeline(self):
        offer = parsed_offer("https://shopee.com.br/product/123/456")
        db = AsyncMock()
        db.get.side_effect = lambda model, *args, **kwargs: (
            self.source
            if model is WhatsAppSource
            else Mock(id=1, is_default=True, user_id=7)
        )
        db.scalars.return_value = Mock()
        db.scalars.return_value.all.return_value = ["123@g.us", "789@g.us"]
        bot = Mock(
            configure=AsyncMock(),
            parse_source_message=AsyncMock(return_value=[offer]),
            process_whatsapp_offers=AsyncMock(),
            passes_source_terms=Mock(return_value=True),
        )
        item = (
            7,
            "123@g.us",
            "a" * 64,
            "current",
            "Air fryer https://shopee.com.br/product/123/456",
            None,
            self.now,
        )
        with (
            patch("backend.worker.whatsapp_source.AsyncSessionLocal") as factory,
            patch("backend.worker.whatsapp_source.UserBotInstance", return_value=bot),
        ):
            factory.return_value.__aenter__.return_value = db
            await process_event(item)
            bot.process_whatsapp_offers.assert_not_awaited()
            self.source.mode = "publish"
            await process_event(item)
            bot.process_whatsapp_offers.assert_awaited_once_with(
                "wa:123@g.us:current", "a" * 64, [offer], None, {"123@g.us", "789@g.us"}
            )

    async def test_private_outgoing_and_stale_messages_are_ignored_before_db(self):
        for payload in (
            {"from": "123@c.us"},
            {"fromMe": True},
            {"source": "api"},
            {"timestamp": int(self.now.timestamp()) - 601},
        ):
            await record_event(self.db, event(self.now, **payload), self.now)
        self.db.execute.assert_not_awaited()

    async def test_only_the_selected_connection_and_no_backlog(self):
        wrong_connection = {**event(self.now), "session": "offers-user-7-connection-2"}
        await record_event(self.db, wrong_connection, self.now)
        await record_event(
            self.db, event(self.now, timestamp=int(self.now.timestamp()) - 90), self.now
        )
        self.assertEqual(self.source.reports, [])
        self.db.commit.assert_not_awaited()


class WhatsAppWebhookTests(TestCase):
    def test_hmac_covers_raw_webhook_body(self):
        app = FastAPI()
        app.include_router(router)
        client = TestClient(app)
        path = "/internal/waha/source-events"
        body = b'{"event":"session.status"}'
        signature = hmac.digest(b"fixture-secret", body, "sha512").hex()
        with (
            patch.dict(os.environ, {"WAHA_SOURCE_WEBHOOK_SECRET": "fixture-secret"}),
            patch(
                "backend.app.api.v1.endpoints.whatsapp_source.record_event",
                new_callable=AsyncMock,
            ) as record,
        ):
            self.assertEqual(
                client.post(
                    path, content=body + b" ", headers={"X-Webhook-Hmac": signature}
                ).status_code,
                401,
            )
            record.assert_not_awaited()
            self.assertEqual(
                client.post(
                    path, content=body, headers={"X-Webhook-Hmac": signature}
                ).status_code,
                204,
            )
            record.assert_awaited_once()

    def test_pending_automatic_delivery_is_cancelled_when_source_changes(self):
        now = datetime.now(timezone.utc)
        with (
            patch("backend.worker.posting_queue.connect") as connection,
            patch("backend.worker.posting_queue.update_status") as update,
            patch(
                "backend.worker.posting_queue.deliver", new_callable=AsyncMock
            ) as deliver,
        ):
            db = connection.return_value.__enter__.return_value
            db.execute.return_value.fetchone.side_effect = [
                (now, now, None, "Oferta", "key", False, "wa:123@g.us:previous"),
                None,
            ]
            post_promotion.run("pending", 7, "-100123", "Oferta", now.timestamp() + 60)
        update.assert_called_once_with(
            "pending", "cancelled", "whatsapp_source_changed", pending_only=True
        )
        deliver.assert_not_awaited()
