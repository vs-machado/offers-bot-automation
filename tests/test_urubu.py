import httpx
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from unittest import TestCase

from backend.app.core.urubu import GROUP, clean_caption, expand_products, preserve_title


class UrubuTests(TestCase):
    def test_quantity(self):
        body = "12 Refil Vanish White 500ml\n\npor 61,52"
        title = "Refil Vanish White 500ml"
        self.assertEqual(preserve_title(GROUP, body, title), "12 " + title)
        self.assertEqual(preserve_title("other", body, title), title)
        self.assertEqual(preserve_title(GROUP, body, "Vanish"), "Vanish")

    def test_teasers(self):
        for intro, title in [
            (
                "🥉 DIGA ADEUS PRA AQUELA MANCHA DE MOSTARDA",
                "12 Refil Vanish White Tira Manchas Líquido 500ml",
            ),
            (
                "🥉 CHEGA DE SEGUIDOR BAFUDO",
                "Pack Colgate Total Original Mint Creme Dental, 6x90g",
            ),
            (
                "🥉 FACILMENTE O MELHOR SABOR DE MONSTER",
                "Energético Monster Ultra Lata 473ml - 6 Unidades",
            ),
            (
                "🥉 UMAS GOTINHAS PRA DAR UM JEITO NAS MADEIXAS",
                "Argan Óleo Reparador 50ml Lola Cosmetics",
            ),
            (
                "🥈 VAMO CUIDAR DESSE BELINHO",
                "Kit Elseve L'Oréal Paris: Creme de Tratamento Colágeno Lifter + Óleo Extraordinário\nDE 98 | POR 49,42",
            ),
            ("🥇 A HORA É AGORA", "Kit de café"),
            ("🥉 NUM DURA 1 DIA AQUI EM CASA", "Pasta de Amendoim 600g"),
            ("🥈 JÁ PEDIRAM ISSO 3 VEZES", "Cafeteira elétrica"),
            ("*🔥 olha essa*", "Pack Colgate"),
        ]:
            tail = (
                title
                + "\n\n🎟️ Resgate o cupom de 25% OFF:\nhttps://example.org/coupon\n\nCompre aqui:\nhttps://example.org/item"
            )
            raw = intro + "\r\n\r\n" + tail
            self.assertEqual(clean_caption(GROUP, raw), tail)
            self.assertEqual(clean_caption("123@g.us", raw), raw)

    def test_keep(self):
        for raw in [
            "SAIU CUPOM NO MERCADO LIVRE\n\n10% OFF acima de R$ 89, limite R$ 40 em Lojas Oficiais\n🎟️ Cupom : MELILI\n\nResgate aqui:\nhttps://example.org/redeem",
            "🎟️ CUPOM MELILI\n\nMercado Livre",
            "🔥 Pack Colgate\n\npor 39,41 à vista",
            "🥇 Shampoo 500ml\n\nKit com refil",
            "🥇 Kit com 3 refis\n\nCafé torrado",
            "🥈 12 Refil Vanish\n\nSabão em pó",
            "🥇 25% OFF\n\nKit com refil",
            "🔥 Pack Colgate\n\n💡selecione Programe e Poupe",
            "🔥 https://example.org\n\nKit com refil",
            "🔥 Pack Colgate\nKit com refil",
        ]:
            self.assertEqual(clean_caption(GROUP, raw), raw)


class ProductTests(IsolatedAsyncioTestCase):
    async def test_direct_product_only(self):
        short = "https://amzn.divulgador.link/example"
        dest = "https://www.amazon.com.br/dp/B123456789"
        calls = []

        def respond(request):
            calls.append(str(request.url))
            return httpx.Response(
                302,
                headers={
                    "Location": dest + "?tag=old"
                    if str(request.url) == short
                    else "https://example.org"
                },
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        with patch("backend.app.core.urubu.httpx.AsyncClient", return_value=client):
            self.assertEqual(await expand_products("other", short), short)
            raw = f"{short} {short} {short}2"
            self.assertEqual(
                await expand_products(GROUP, raw), f"{dest} {dest} {short}2"
            )
        self.assertEqual(calls, [short, short + "2"])
