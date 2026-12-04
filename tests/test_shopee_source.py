from decimal import Decimal
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch

from backend.app.core.shopee_source import ShopeeSourceSettings, parse_product
from backend.worker.manager import UserBotInstance


def product(item=6):
    return {
        "shopId": 5,
        "itemId": item,
        "productName": "Air fryer",
        "priceMin": "129.90",
        "priceMax": "129.90",
        "priceDiscountRate": 30,
        "imageUrl": "https://cf.shopee.com.br/bad",
    }


class ShopeeSourceTests(TestCase):
    def test_only_single_price_and_above_threshold_enters_source(self):
        item = parse_product(product(), 25)
        self.assertEqual(item.price, Decimal("129.90"))
        self.assertEqual(item.offer.price, "R$ 129,90")
        self.assertEqual(item.product_key, "SHOPEE:5:6")
        self.assertIsNone(item.image_url)
        for fields in (
            {"priceMax": "189"},
            {"priceMin": "NaN"},
            {"priceDiscountRate": 5},
            {"itemId": "../cart"},
        ):
            self.assertIsNone(parse_product({**product(), **fields}, 25))


class ShopeeSourceCollectionTests(IsolatedAsyncioTestCase):
    async def test_opt_in_dispatches_only_new_offers_to_shared_pipeline(self):
        bot = UserBotInstance(7, Mock(), poster=Mock())
        bot._destination_chat_ids = ("chat",)
        client = bot._shopee = Mock()
        client.search_products.return_value = [product(i) for i in range(1, 9)]
        with (
            patch.object(bot, "_process_offers", new_callable=AsyncMock) as route,
            patch(
                "backend.worker.manager.claim_observation",
                side_effect=[False, True, True, True],
            ) as claim,
        ):
            await bot.collect_shopee()
            client.search_products.assert_not_called()
            bot._shopee_source = ShopeeSourceSettings(enabled=True, keyword="air fryer")
            await bot.collect_shopee()
            client.search_products.assert_called_once_with("air fryer")
            self.assertEqual(claim.call_count, 4)
            self.assertEqual(route.await_count, 3)
            source, _, offers, _ = route.await_args_list[0].args
            self.assertEqual(source, "shopee-api")
            self.assertTrue(offers[0].url.endswith("/5/2"))
