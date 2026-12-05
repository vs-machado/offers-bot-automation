from datetime import datetime, timezone
from decimal import Decimal
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock, Mock, patch

from fastapi import Response

from backend.app.api.v1.endpoints.users import list_shopee_debug_runs
from backend.app.core.shopee_source import ShopeeSourceSettings
from backend.worker.manager import UserBotInstance
from backend.worker.posting_queue import post_promotion


def product(item, **overrides):
    return {
        "shopId": 5,
        "itemId": item,
        "productName": "Air fryer",
        "priceMin": "129.90",
        "priceMax": "129.90",
        "priceDiscountRate": 30,
        **overrides,
    }


class ShopeeDebugFeedTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot = UserBotInstance(7, Mock(), poster=Mock())
        self.bot._shopee = Mock()
        self.bot._shopee_source = ShopeeSourceSettings(
            enabled=True, debug_mode=True, keyword="air fryer", minimum_discount=25
        )

    async def test_saved_terms_rotate_with_their_own_discounts(self):
        self.bot._shopee_source = ShopeeSourceSettings.model_validate(
            {
                "enabled": True,
                "debug_mode": True,
                "searches": [
                    {"keyword": "air fryer", "minimum_discount": 25},
                    {"keyword": "monitor", "minimum_discount": 35},
                ],
            }
        )
        self.bot._shopee.search_products.return_value = [product(5)]
        with (
            patch("backend.worker.manager.save_debug_run") as save,
            patch(
                "backend.worker.manager.recent_observations",
                side_effect=lambda *_: set(),
            ),
        ):
            for _ in range(3):
                await self.bot.collect_shopee()
        self.assertEqual(
            [call.args for call in self.bot._shopee.search_products.call_args_list],
            [("air fryer",), ("monitor",), ("air fryer",)],
        )
        self.assertEqual(
            [call.args[1].items[0].decision for call in save.call_args_list],
            ["eligible", "below_discount", "eligible"],
        )

    async def test_poll_without_destinations_explains_decisions_and_never_routes(self):
        self.bot._shopee.search_products.return_value = [
            product(1, priceDiscountRate=19),
            product(2, priceMax="200.00"),
            product(3),
            product(4),
            product(4),
            product(5),
            product(6),
            product(7),
            None,
        ]
        with (
            patch(
                "backend.worker.manager.recent_observations",
                return_value={
                    ("SHOPEE:5:3", Decimal("129.90")),
                },
            ) as recent,
            patch("backend.worker.manager.claim_observation") as claim,
            patch("backend.worker.manager.save_debug_run") as save,
            patch.object(self.bot, "_process_offers", new_callable=AsyncMock) as route,
        ):
            self.assertTrue(self.bot.shopee_source_active)
            await self.bot.collect_shopee()

        claim.assert_not_called()
        route.assert_not_awaited()
        self.bot._shopee.create_link.assert_not_called()
        self.assertEqual(recent.call_args.args[0], 7)
        user_id, run = save.call_args.args
        self.assertEqual(user_id, 7)
        self.assertEqual(run.matching_destinations, 0)
        self.assertEqual(run.keyword, "air fryer")
        self.assertEqual(run.minimum_discount, 25)
        self.assertEqual(
            [item.decision for item in run.items],
            [
                "below_discount",
                "price_range",
                "duplicate",
                "eligible",
                "duplicate",
                "eligible",
                "eligible",
                "poll_limit",
                "invalid_product",
            ],
        )

    async def test_provider_failure_is_recorded_without_upstream_error_text(self):
        self.bot._shopee.search_products.side_effect = RuntimeError(
            "raw provider error"
        )
        with patch("backend.worker.manager.save_debug_run") as save:
            with self.assertRaises(RuntimeError):
                await self.bot.collect_shopee()
        run = save.call_args.args[1]
        self.assertTrue(run.provider_error)
        self.assertEqual(run.items, [])
        self.assertNotIn("raw provider error", run.model_dump_json())

    async def test_debug_history_uses_current_user_only(self):
        response = Response()
        with patch(
            "backend.app.api.v1.endpoints.users.get_debug_runs", return_value=[]
        ) as read:
            self.assertEqual(await list_shopee_debug_runs(response, Mock(id=42)), [])
        read.assert_called_once_with(42)
        self.assertEqual(response.headers["Cache-Control"], "no-store")


class ShopeeDebugPostingTests(TestCase):
    def test_cancels_already_queued_official_offer_before_delivery(self):
        with (
            patch("backend.worker.posting_queue.connect") as connect,
            patch("backend.worker.posting_queue.update_status") as update,
            patch(
                "backend.worker.posting_queue.deliver", new_callable=AsyncMock
            ) as deliver,
        ):
            now = datetime.now(timezone.utc)
            conn = MagicMock()
            connect.return_value.__enter__.return_value = conn
            conn.execute.return_value.fetchone.return_value = (
                now,
                now,
                None,
                "Oferta",
                "product-key",
                False,
                "shopee-api",
            )
            conn.execute.return_value.fetchall.return_value = [
                ('{"debug_mode": true}',)
            ]
            post_promotion.run("offer-1", 7, "chat-1", "Oferta", now.timestamp() + 300)

        update.assert_called_once_with(
            "offer-1", "cancelled", "shopee_debug_mode", pending_only=True
        )
        deliver.assert_not_awaited()
