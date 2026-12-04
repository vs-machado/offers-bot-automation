from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import MagicMock, patch

from backend.app.core.delivery_preview import preview_delivery


class DeliveryPreviewTests(TestCase):
    @patch("backend.app.core.delivery_preview.connect")
    def test_foreign_record_has_no_preview(self, connect):
        conn = connect.return_value.__enter__.return_value
        conn.execute.return_value.fetchone.return_value = None
        self.assertIsNone(preview_delivery(7, "delivery"))
        self.assertEqual(conn.execute.call_args.args[1], ("delivery", 7))

    @patch("backend.app.core.delivery_preview.connect")
    def test_category_rejection_preserves_caption_and_only_reads(self, connect):
        conn = connect.return_value.__enter__.return_value
        now = datetime.now(timezone.utc)
        audit, target = MagicMock(), MagicMock()
        audit.fetchone.return_value = (
            "chat",
            "Olá",
            None,
            "TV",
            "tech",
            "key",
            now,
            now,
            now + timedelta(minutes=5),
            None,
            "queued",
        )
        target.fetchone.return_value = ("telegram", "group", ["home"], None)
        conn.execute.side_effect = [audit, target]
        result = preview_delivery(7, "delivery")
        self.assertEqual(result["text"], "Olá")
        self.assertEqual(result["status"], "blocked")
        self.assertIn("categoria", result["reason"])
        self.assertTrue(
            all(
                call.args[0].lstrip().startswith("SELECT")
                for call in conn.execute.call_args_list
            )
        )
