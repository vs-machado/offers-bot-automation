import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call, patch

from cryptography.fernet import Fernet
from fastapi import HTTPException

from backend.app.api.v1.endpoints.users import _validate_config, update_config
from backend.app.schemas.user import UserConfigCreate
from backend.worker.manager import UserBotInstance

SOURCE = "https://t.me/promotom"
OTHER_SOURCE = "https://t.me/promochina"
ALLOWLISTS = [{"source": SOURCE, "terms": ["placa de vídeo", "SSD"]}]
BLACKLISTS = [{"source": SOURCE, "terms": ["usada"]}]


def source_config(**data):
    return UserConfigCreate(config_type="source_chats", config_data=data)


class SourceAllowlistTests(unittest.IsolatedAsyncioTestCase):
    def test_validates_and_normalizes_allowlist(self):
        config = source_config(
            source_chats=[SOURCE],
            source_allowlists=[
                {
                    "source": "@PROMOTOM",
                    "terms": [" placa  de vídeo ", "PLACA DE VIDEO", "SSD"],
                }
            ],
        )
        _validate_config(config, [SOURCE])
        self.assertEqual(config.config_data["source_allowlists"], ALLOWLISTS)

        with self.assertRaises(HTTPException):
            _validate_config(
                source_config(
                    source_chats=[SOURCE],
                    source_allowlists=[{"source": OTHER_SOURCE, "terms": ["SSD"]}],
                ),
                [SOURCE],
            )

    async def test_omitted_allowlist_is_preserved_and_explicit_empty_list_clears_it(
        self,
    ):
        saved = SimpleNamespace(
            id=1,
            user_id=7,
            config_type="source_chats",
            config_data=json.dumps(
                {"source_chats": [SOURCE], "source_allowlists": ALLOWLISTS}
            ),
        )
        result = MagicMock()
        result.scalar_one_or_none.return_value = saved
        db = AsyncMock()
        db.execute.return_value = result
        user = SimpleNamespace(id=7)
        with (
            patch.dict(
                "os.environ",
                {"CREDENTIALS_ENCRYPTION_KEY": Fernet.generate_key().decode()},
            ),
            patch(
                "backend.app.api.v1.endpoints.users.enabled_source_groups",
                return_value=[SimpleNamespace(url=SOURCE)],
            ),
        ):
            response = await update_config(
                1,
                source_config(source_chats=[], source_blacklists=BLACKLISTS),
                user,
                db,
            )
            self.assertEqual(response["config_data"]["source_allowlists"], ALLOWLISTS)
            response = await update_config(
                1, source_config(source_chats=[SOURCE], source_allowlists=[]), user, db
            )
            self.assertNotIn("source_allowlists", response["config_data"])
            self.assertEqual(response["config_data"]["source_blacklists"], BLACKLISTS)

    async def test_filters_each_offer_before_dedup_and_only_for_configured_source(self):
        bot = UserBotInstance(user_id=7, db_factory=MagicMock())
        self.addCleanup(bot.close)
        result = MagicMock()
        result.scalars.return_value.all.return_value = [
            SimpleNamespace(
                user_id=7,
                config_type="source_chats",
                config_data=json.dumps(
                    {
                        "source_chats": [SOURCE, OTHER_SOURCE],
                        "source_allowlists": ALLOWLISTS,
                        "source_blacklists": BLACKLISTS,
                    }
                ),
            ),
            SimpleNamespace(
                user_id=7,
                config_type="amazon",
                config_data=json.dumps({"source_allowlists": []}),
            ),
        ]
        db = AsyncMock()
        db.execute.return_value = result
        with patch.object(bot, "_load_destination_chat_ids", return_value=[]):
            await bot.configure(db)

        offers = [
            SimpleNamespace(title="PLACA DE VIDEO RTX", url="phrase"),
            SimpleNamespace(title="ssd portátil", url="word"),
            SimpleNamespace(title="Placa de vídeo usada", url="blacklisted"),
            SimpleNamespace(title="Acessório MicroSSD", url="partial"),
            SimpleNamespace(title=None, url="untitled"),
        ]
        store = SimpleNamespace(seen=AsyncMock(return_value=True))
        with (
            patch("backend.worker.manager.extract_offers_async", return_value=offers),
            patch("backend.worker.manager.PgOfferStore", return_value=store),
        ):
            await bot.process_message(SOURCE, 1, "post de múltiplas ofertas")
            await bot.process_message(OTHER_SOURCE, 2, "mesmas ofertas de outra origem")

        self.assertEqual(
            store.seen.await_args_list,
            [call(SOURCE, 1, "phrase"), call(SOURCE, 1, "word")]
            + [call(OTHER_SOURCE, 2, offer.url) for offer in offers],
        )
