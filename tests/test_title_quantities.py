import unittest

from offers_bot.main import format_outgoing_offer
from offers_bot.parser import _extract_offers


class TitleQuantityTests(unittest.IsolatedAsyncioTestCase):
    url = "https://amzn.to/example"

    def _parse(self, source, title):
        (offer,) = _extract_offers(
            f"{source}\n\nR$ 18,90\n\n{self.url}",
            {
                "classification": "product",
                "products": [{"title": title, "urls": [self.url]}],
            },
        )
        return offer

    async def test_retains_source_count_in_history_and_publication(self):
        offer = self._parse("🔥 **4 × Escovas de Bambu Macias**", "Escovas de bambu")
        self.assertEqual(offer.title, "4x Escovas de bambu")
        post = await format_outgoing_offer(offer, "https://amzn.to/affiliate")
        self.assertEqual(post.splitlines()[0], offer.title)
        self.assertIn("💰 R$ 18,90", post)
        self.assertNotIn("carrinho", post)

    async def test_explicit_title_count_and_installments_both_survive(self):
        offer = self._parse("7x Meias de algodão\nEm 3x sem juros", "Meias de algodão")
        post = await format_outgoing_offer(offer, self.url)
        self.assertEqual(post.splitlines()[0], "7x [3X SEM JUROS] Meias de algodão")

    def test_does_not_duplicate_or_borrow_a_count(self):
        cases = (
            ("3x Esponjas", "3x Esponjas"),
            ("3x Esponjas\nPanos de limpeza", "Panos de limpeza"),
            ("3x Panos de limpeza\n5x Panos de limpeza", "Panos de limpeza"),
            ("3x Panos de limpeza\nPanos de limpeza", "Panos de limpeza"),
            ("Em 3x sem juros\nPanos de limpeza", "Panos de limpeza"),
            ("Kit com 6 panos", "Kit com 6 panos"),
        )
        for source, title in cases:
            with self.subTest(source=source):
                self.assertEqual(self._parse(source, title).title, title)
