import json
import unittest

import httpx

from backend.app.core.shopee_attribution import (
    destination_sub_id,
    summarize_conversions,
)
from offers_bot.shopee import ShopeeClient


class ShopeeAttributionTests(unittest.TestCase):
    def test_signed_link_contains_one_destination_tag(self):
        tag = destination_sub_id(2, "group@g.us")

        def handle(request):
            payload = json.loads(request.content)
            self.assertEqual(payload["variables"]["input"]["subIds"], [tag])
            self.assertIn("Credential=app", request.headers["Authorization"])
            return httpx.Response(
                200,
                json={
                    "data": {
                        "generateShortLink": {
                            "shortLink": "https://s.shopee.com.br/test"
                        }
                    }
                },
            )

        with httpx.Client(transport=httpx.MockTransport(handle)) as http:
            client = ShopeeClient("app", "secret", http, http)
            self.assertEqual(
                client.short_link("https://shopee.com.br/product/1/2", tag),
                "https://s.shopee.com.br/test",
            )
        self.assertNotEqual(tag, destination_sub_id(3, "group@g.us"))

    def test_ignore_other_tenants_and_do_not_count_unconfirmed_commission(self):
        tag = destination_sub_id(1, "chat")
        completed = {"orderId": "abc", "orderStatus": "COMPLETED"}
        node = {
            "conversionId": 1,
            "utmContent": f"{tag}----",
            "totalCommission": "1.25",
            "orders": [completed],
        }
        mixed = {
            **node,
            "conversionId": 2,
            "totalCommission": "9.99",
            "orders": [
                {**completed, "orderId": "def"},
                {"orderId": "ghi", "orderStatus": "PENDING"},
            ],
        }
        foreign = {
            **node,
            "conversionId": 3,
            "utmContent": destination_sub_id(2, "chat"),
        }
        self.assertEqual(
            summarize_conversions(
                [node, node, mixed, foreign], {tag: {"chat_id": "chat"}}
            ),
            [{"chat_id": "chat", "orders": 2, "commission": "1.25"}],
        )
