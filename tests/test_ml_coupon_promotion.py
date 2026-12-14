import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from cryptography.fernet import Fernet
from fastapi import HTTPException

from backend.app.api.v1.endpoints.users import _validate_config, update_config
from backend.app.core.credentials import MASK, decrypt_config
from backend.app.schemas.user import UserConfigCreate
from backend.worker.manager import UserBotInstance
from offers_bot.ml_coupon import ML_COUPON_PROMOTION_LINK
from offers_bot.models import AffiliateLink
from offers_bot.parser import extract_offers

SHORT = "https://mercadolivre.com/sec/2U6U32Q"
ORIGINAL = "https://meli.la/1uDk4iS"
MINE = "https://mercadolivre.com/sec/A123456"
OTHER_USER = "https://meli.la/B123456"
TERMS = "12% OFF acima de R$ 79, limite de R$ 60: OFFDOZE"
MESSAGE = f"Cupons do Mercado Livre\n{TERMS}\nSó no app: MAISDEZ\nResgate aqui: {SHORT}\n{ORIGINAL}\nbit.ly/OutroLink"
CREDENTIALS = {
    "ml_affiliate_tag": "my-tag",
    "ml_cookie_header": "fake=1",
    "ml_csrf_token": "fake",
}


def config(**values):
    return UserConfigCreate(config_type="mercado_livre", config_data=values)


class MercadoLivrePromotionTests(unittest.IsolatedAsyncioTestCase):
    def test_optional_setting_and_unsafe_urls(self):
        _validate_config(config(**CREDENTIALS))
        for url in (MINE, OTHER_USER, "https://www.mercadolivre.com.br/cupons", ""):
            entry = config(**CREDENTIALS, ml_coupon_promotion_link=f" {url} ")
            _validate_config(entry)
            self.assertEqual(entry.config_data[ML_COUPON_PROMOTION_LINK], url)
        for url in (
            None,
            42,
            "javascript:alert(1)",
            MINE.replace("https", "http"),
            MINE.replace("mercadolivre.com", "mercadolivre.com.example"),
            MINE.replace("mercadolivre.com", "user@mercadolivre.com"),
            MINE.replace("mercadolivre.com", "mercadolivre.com:443"),
            MINE + "?next=https://example.com",
            MINE + "#",
            MINE + "\n",
            MINE + "\\@example.com",
            "https://meli.la/%2f%2fexample.com",
            "https://www.mercadolivre.com.br/p/MLB19603205",
        ):
            with self.subTest(url=url), self.assertRaises(HTTPException) as exc:
                _validate_config(config(**CREDENTIALS, ml_coupon_promotion_link=url))
            self.assertEqual(exc.exception.status_code, 400)

    async def test_owned_update_preserves_credentials_and_allows_explicit_clear(self):
        saved = SimpleNamespace(
            id=3,
            user_id=7,
            config_type="mercado_livre",
            config_data=json.dumps(CREDENTIALS),
        )
        db = AsyncMock()
        db.execute.return_value = MagicMock()
        db.execute.return_value.scalar_one_or_none.return_value = saved
        user = SimpleNamespace(id=7)
        with patch.dict(
            "os.environ", {"CREDENTIALS_ENCRYPTION_KEY": Fernet.generate_key().decode()}
        ):
            response = await update_config(
                3, config(ml_coupon_promotion_link=MINE), user, db
            )
            self.assertEqual(response["config_data"][ML_COUPON_PROMOTION_LINK], MINE)
            self.assertEqual(response["config_data"]["ml_cookie_header"], MASK)
            await update_config(3, config(ml_csrf_token=MASK), user, db)
            self.assertEqual(
                decrypt_config(saved.config_data, 7, "mercado_livre"),
                {**CREDENTIALS, ML_COUPON_PROMOTION_LINK: MINE},
            )
            await update_config(3, config(ml_coupon_promotion_link=""), user, db)
            self.assertEqual(
                decrypt_config(saved.config_data, 7, "mercado_livre"),
                {**CREDENTIALS, ML_COUPON_PROMOTION_LINK: ""},
            )

    async def test_worker_uses_owned_link_or_skips_without_http(self):
        with patch(
            "offers_bot.parser.parse_with_llm",
            return_value={"classification": "product"},
        ):
            (offer,) = extract_offers(MESSAGE)
            (second,) = extract_offers(MESSAGE.replace("OFFDOZE", "OUTROCUPOM"))
            (legacy,) = extract_offers(MESSAGE.replace(SHORT, ORIGINAL))
            (product,) = extract_offers(
                f"Notebook Lenovo\nR$ 4999\nCupom: EXTRA5\n{ORIGINAL}"
            )
        self.assertTrue(offer.ml_coupon_only)
        self.assertTrue(legacy.ml_coupon_only)
        self.assertFalse(product.ml_coupon_only)

        for user_id, link in enumerate(
            (MINE, OTHER_USER, "", "https://example.com"), 1
        ):
            with self.subTest(link=link):
                db = AsyncMock()
                db.execute.return_value = MagicMock()
                db.execute.return_value.scalars.return_value.all.return_value = [
                    SimpleNamespace(
                        user_id=user_id,
                        config_type="mercado_livre",
                        config_data=json.dumps(
                            {
                                **CREDENTIALS,
                                ML_COUPON_PROMOTION_LINK: link,
                                "browser_resolver_enabled": False,
                            }
                        ),
                    ),
                    SimpleNamespace(
                        user_id=user_id,
                        config_type="amazon",
                        config_data=json.dumps(
                            {ML_COUPON_PROMOTION_LINK: "https://meli.la/Z123456"}
                        ),
                    ),
                ]
                factory = MagicMock()
                factory.return_value.__aenter__.return_value = db
                bot = UserBotInstance(user_id, factory, poster=MagicMock())
                self.addCleanup(bot.close)
                with patch.object(
                    bot, "_load_destination_chat_ids", return_value=["-1001"]
                ):
                    await bot.configure(db)
                with (
                    patch("backend.worker.manager.PgOfferStore") as store_cls,
                    patch.object(
                        bot, "_send_offer_with_image", new_callable=AsyncMock
                    ) as send,
                    patch.object(
                        bot._ml,
                        "create_link",
                        side_effect=AssertionError("Unexpected product conversion"),
                    ) as convert,
                ):
                    store = store_cls.return_value
                    store.seen = AsyncMock(return_value=False)
                    store.seen_product_key = AsyncMock(return_value=False)
                    store.seen_affiliate_url = AsyncMock(return_value=True)
                    store.mark = AsyncMock()
                    await bot._process_offers("source", 1, [offer], None)
                    await bot._process_offers("source", 2, [second], None)
                    convert.assert_not_called()
                    store.seen_affiliate_url.assert_not_awaited()
                    if link not in (MINE, OTHER_USER):
                        send.assert_not_awaited()
                        continue
                    self.assertEqual(send.await_count, 2)
                    for call, terms in zip(
                        send.await_args_list,
                        (TERMS, TERMS.replace("OFFDOZE", "OUTROCUPOM")),
                    ):
                        text = call.args[0]
                        self.assertIn(terms, text)
                        self.assertIn("Só no app: MAISDEZ", text)
                        self.assertEqual(text.count(link), 1)
                        self.assertNotIn(SHORT, text)
                        self.assertNotIn(ORIGINAL, text)
                        self.assertNotIn("bit.ly/OutroLink", text)
                    self.assertNotEqual(
                        store.mark.await_args_list[0].args[-1],
                        store.mark.await_args_list[1].args[-1],
                    )
                    # With a coupon default set, a normal product still uses conversion.
                    product_affiliate = "https://meli.la/P123456"
                    convert.side_effect = None
                    convert.return_value = AffiliateLink(
                        short_url=product_affiliate,
                        long_url=None,
                        origin_url=product.url,
                        raw_text=None,
                        product_key="ml:product",
                    )
                    store.seen_affiliate_url.return_value = False
                    await bot._process_offers("source", 3, [product], None)
                    convert.assert_called_once_with(product.url, resolve_image=True)
                    self.assertEqual(send.await_count, 3)
                    self.assertIn(product_affiliate, send.await_args.args[0])
                    self.assertNotIn(link, send.await_args.args[0])
