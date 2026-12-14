import unittest
from unittest.mock import patch

import httpx

from offers_bot.main import format_outgoing_offer
from offers_bot.mercado_livre import MercadoLivreClient, UnsupportedOfferError
from offers_bot.parser import PLATFORM_MERCADO_LIVRE, extract_offers

SHORT_URL = "https://mercadolivre.com/sec/2U6U32Q"
LIST_URL = (
    "https://www.mercadolivre.com.br/social/promotom/lists/"
    "8f90988a-1c69-4f23-8b26-76286c3cdc87"
)
CONDITIONS = "8% OFF em R$ 159 Limite de R$ 20 OFF: PROMOPRACASAHJ"
MESSAGE = (
    f"Cupom Mercado Livre\n{CONDITIONS}\nSomente pelo app\n"
    f"-Resgate aqui: {SHORT_URL}\n-Anúncio"
)


class MercadoLivreCouponShortLinkTest(unittest.IsolatedAsyncioTestCase):
    def make_client(self, handler):
        http = httpx.Client(
            transport=httpx.MockTransport(handler),
            follow_redirects=True,
            cookies={"session": "mock-secret"},
            headers={"x-csrf-token": "mock-secret"},
            auth=("mock-user", "mock-password"),
        )
        self.addCleanup(http.close)
        return MercadoLivreClient("mock-tag", "cookie=mock", "mock-csrf", client=http)

    def parse(self, text):
        # A misleading LLM classification must not erase coupon terms or invent a price.
        with patch(
            "offers_bot.parser.parse_with_llm",
            return_value={
                "classification": "product",
                "source_advertising_spans": [CONDITIONS, "Somente pelo app"],
                "product": {"title": "Wrong", "coupon": "WRONGCODE"},
            },
        ):
            return extract_offers(text)

    async def test_sample_converts_to_list_and_keeps_source_terms(self):
        requests = []
        intermediate = "https://www.mercadolivre.com.br/sec/2U6U32Q"

        def handler(request):
            self.assertEqual(request.method, "GET")
            for header in ("cookie", "authorization", "x-csrf-token"):
                self.assertNotIn(header, request.headers)
            requests.append(str(request.url))
            location = (
                intermediate
                if str(request.url) == SHORT_URL
                else f"{LIST_URL}?matt_tool=54541970&forceInApp=true"
            )
            return httpx.Response(302, headers={"location": location})

        client = self.make_client(handler)
        for text in (MESSAGE, MESSAGE.replace("\n", "; ")):
            with self.subTest(text=text):
                (offer,) = self.parse(text)
                self.assertEqual(offer.platform, PLATFORM_MERCADO_LIVRE)
                self.assertEqual(offer.coupon, "PROMOPRACASAHJ")
                self.assertEqual(offer.url, SHORT_URL)
                self.assertEqual(offer.llm_result["classification"], "coupon")
                self.assertIsNone(offer.price)

                link = client.create_link(offer.url)
                self.assertEqual(link.short_url, LIST_URL)
                self.assertIsNone(link.image_url)
                rendered = await format_outgoing_offer(offer, link.short_url)
                self.assertIn(CONDITIONS, rendered)
                self.assertIn("Somente pelo app", rendered)
                self.assertIn(f"Lista de sugestões: {LIST_URL}", rendered)
                self.assertNotIn("Resgate aqui", rendered)
                self.assertNotIn(SHORT_URL, rendered)
                self.assertEqual(rendered.count("Anúncio"), 1)
        self.assertEqual(requests, [SHORT_URL, intermediate] * 2)

    def test_parser_rejects_unlabelled_and_invalid_short_links(self):
        self.assertEqual(self.parse(f"Cupom Mercado Livre\n{SHORT_URL}"), [])
        self.assertEqual(self.parse(f"Produto\nResgate aqui: {SHORT_URL}"), [])
        for url in (
            "https://mercadolivre.com/login",
            "http://mercadolivre.com/sec/2U6U32Q",
            "https://mercadolivre.com.example/sec/2U6U32Q",
            "https://user@mercadolivre.com/sec/2U6U32Q",
            "https://mercadolivre.com:444/sec/2U6U32Q",
            "https://mercadolivre.com/sec/2U6U32Q;extra",
            "https://mercadolivre.com/sec/2U6U32Q?next=https://example.com",
        ):
            with self.subTest(url=url):
                self.assertEqual(self.parse(MESSAGE.replace(SHORT_URL, url)), [])
                client = self.make_client(
                    lambda _: self.fail("Unexpected HTTP request")
                )
                with self.assertRaises(UnsupportedOfferError):
                    client.create_link(url)

    def test_unapproved_destinations_are_never_requested(self):
        for location in (
            "https://example.com/social/x/lists/8f90988a-1c69-4f23-8b26-76286c3cdc87",
            "https://127.0.0.1/sec/2U6U32Q",
            "https://www.mercadolivre.com.br/social/promotom",
            "https://www.mercadolivre.com.br/cupons",
            "https://www.mercadolivre.com.br/something/p/MLB19603205",
            f"{LIST_URL}?next=https://example.com",
            LIST_URL.replace("https:", "http:"),
        ):
            with self.subTest(location=location):

                def handler(request):
                    self.assertEqual(str(request.url), SHORT_URL)
                    self.assertEqual(request.method, "GET")
                    return httpx.Response(302, headers={"location": location})

                with self.assertRaises(UnsupportedOfferError):
                    self.make_client(handler).create_link(SHORT_URL)

    def test_redirect_loop_is_bounded(self):
        requests = []

        def handler(request):
            self.assertEqual(str(request.url), SHORT_URL)
            requests.append(request)
            return httpx.Response(302, headers={"location": "/sec/2U6U32Q"})

        with self.assertRaises(UnsupportedOfferError):
            self.make_client(handler).create_link(SHORT_URL)
        self.assertEqual(len(requests), 5)

    async def test_unverified_secondary_coupon_link_is_not_forwarded(self):
        product_url = "https://www.mercadolivre.com.br/product/p/MLB19603205"
        (offer,) = self.parse(f"{product_url}\n{MESSAGE}")
        client = self.make_client(
            lambda _: httpx.Response(302, headers={"location": "https://example.com"})
        )
        with self.assertLogs(level="WARNING"):
            rendered = await format_outgoing_offer(
                offer, "https://meli.la/mine", affiliate_client=client
            )
        self.assertIn("https://meli.la/mine", rendered)
        self.assertIn(CONDITIONS, rendered)
        self.assertNotIn(SHORT_URL, rendered)
        self.assertNotIn("Resgate aqui", rendered)
