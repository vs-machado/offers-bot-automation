from datetime import datetime, timedelta, timezone
from decimal import Decimal
import unittest
from unittest.mock import MagicMock, patch

from backend.worker import x_offers


class XHashtagTests(unittest.TestCase):
    def test_only_explicit_product_and_brand_tags_are_added(self):
        for title, suffix in (
            ("Smartphone Samsung Galaxy S24", "#Smartphone #Samsung"),
            ("iPhone 16e Apple", "#iPhone #Apple"),
            ("Cafeteira de Inox", "#Cafeteira"),
            ("Robô Aspirador Xiaomi", "#Aspirador #Xiaomi"),
            ("Fones Bluetooth JBL", "#FoneDeOuvido #JBL"),
            ("Notebook Dell Samsung", "#Notebook #Dell"),
            ("Monitor viral Black Friday", "#Monitor"),
            ("TV LG", "#TV #LG"),
            ("Fritadeira elétrica Mondial", "#Fritadeira #Mondial"),
        ):
            with self.subTest(title=title):
                text = f"{title}\nR$ 100,00\nhttps://example.com/deal\n- Anúncio"
                result = x_offers.add_product_hashtags(text, title)
                self.assertEqual(result, text + "\n\n" + suffix)
                self.assertLessEqual(result.count("#"), 2)
                self.assertEqual(x_offers.add_product_hashtags(result, title), result)

    def test_unknown_products_accessories_and_existing_hashtags_stay_intact(self):
        for title, text in (
            ("Produto Samsung", "Produto Samsung"),
            ("Capa para Smartphone Samsung", "Capa para Smartphone Samsung"),
            ("Cafeteira de Inox", "Cafeteira de Inox #CAFETEIRA"),
        ):
            with self.subTest(title=title):
                self.assertEqual(x_offers.add_product_hashtags(text, title), text)

    def test_length_budget_adds_two_one_or_zero_without_truncation(self):
        title = "Smartphone Samsung"
        for size, suffix in (
            (256, "\n\n#Smartphone #Samsung"),
            (267, "\n\n#Smartphone"),
            (268, "\n\n#Samsung"),
            (271, ""),
        ):
            with self.subTest(size=size):
                text = "a" * size
                self.assertEqual(
                    x_offers.add_product_hashtags(text, title), text + suffix
                )

    def test_urls_use_x_length_and_emoji_use_conservative_weight(self):
        title = "Monitor IPS"
        url = "https://example.com/" + "a" * 500
        text = "界" * 123 + "\n" + url
        result = x_offers.add_product_hashtags(text, title)
        self.assertEqual(result, text + "\n\n#Monitor")
        self.assertEqual(x_offers.add_product_hashtags("界" + text, title), "界" + text)

    def test_reservation_enriches_both_x_paths_without_changing_product_key(self):
        now = datetime(2026, 12, 1, 15, tzinfo=timezone.utc)
        offer = x_offers.Offer(
            "delivery", "Cafeteira", "Amazon", Decimal(100), False, now
        )
        text = "Cafeteira\nR$ 100,00\nhttps://example.com/deal\n- Anúncio"
        for buffer in (False, True):
            with self.subTest(buffer=buffer):
                conn = MagicMock()
                conn.execute.return_value.fetchall.return_value = []
                conn.execute.return_value.fetchone.return_value = (offer.delivery_id,)
                with (
                    patch.object(x_offers, "connect") as connect,
                    patch.object(x_offers, "candidates", return_value=[(offer, text)]),
                ):
                    connect.return_value.__enter__.return_value = conn
                    result = x_offers.reserve(
                        x_offers.Settings(1, "chosen", "https://example.com"),
                        now,
                        buffer=buffer,
                    )
                self.assertEqual(result, (offer, text + "\n\n#Cafeteira"))
                insert = conn.execute.call_args_list[-1]
                self.assertEqual(insert.args[1], (offer.delivery_id, offer.key, now))

    def test_hashtags_do_not_allow_a_recent_product_to_be_reserved_again(self):
        now = datetime(2026, 12, 1, 15, tzinfo=timezone.utc)
        offer = x_offers.Offer(
            "new-delivery", "Cafeteira", "Amazon", Decimal(100), False, now
        )
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            (offer.key, now - timedelta(days=2))
        ]
        with (
            patch.object(x_offers, "connect") as connect,
            patch.object(x_offers, "candidates", return_value=[(offer, "Cafeteira")]),
        ):
            connect.return_value.__enter__.return_value = conn
            self.assertIsNone(
                x_offers.reserve(
                    x_offers.Settings(1, "chosen", "https://example.com"), now
                )
            )
        self.assertEqual(conn.execute.call_count, 2)
