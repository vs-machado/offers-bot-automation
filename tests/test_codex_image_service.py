import base64
from io import BytesIO
import json
import importlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from PIL import Image

from local_image_service import app as service


def encoded_image():
    output = BytesIO()
    Image.new("RGB", (10, 20), "white").save(output, "PNG")
    return base64.b64encode(output.getvalue()).decode()


class LegacyConsentTests(unittest.TestCase):
    def test_migration_preserves_legacy_and_requires_new_consent(self):
        from cryptography.fernet import Fernet
        from backend.app.core.credentials import encrypt_config
        from backend.app.core.status_image_config import CONFIG_TYPE, image_config

        with patch.dict(
            os.environ, {"CREDENTIALS_ENCRYPTION_KEY": Fernet.generate_key().decode()}
        ):
            legacy = encrypt_config(
                {"enabled": True, "api_key": "legacy"}, 1, "status_openai_images"
            )
            self.assertNotEqual(CONFIG_TYPE, "status_openai_images")
            self.assertEqual(image_config(legacy, 1), {})
            current = encrypt_config(
                {"enabled": True, "allow_automatic": False}, 1, CONFIG_TYPE
            )
            self.assertTrue(image_config(current, 1)["enabled"])
            self.assertEqual(image_config(current, 2), {})
        migration = importlib.import_module(
            "backend.alembic.versions.0033_remove_status_image_keys"
        )
        migration.upgrade()
        migration.downgrade()


class CodexServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_socket_auth_and_generation(self):
        with tempfile.TemporaryDirectory() as directory:
            token = Path(directory) / "token"
            token.write_text("x" * 40)

            async def socket_app(scope, receive, send):
                scope["server"] = ("/tmp/test.sock", None)
                await service.app(scope, receive, send)

            payload = {
                "template": encoded_image(),
                "photo": encoded_image(),
                "prompt": "offer",
            }
            with (
                patch.dict(os.environ, {"STATUS_IMAGE_SERVICE_TOKEN_FILE": str(token)}),
                patch.object(
                    service, "generate", new_callable=AsyncMock, return_value=b"art"
                ) as generate,
            ):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=socket_app),
                    base_url="http://localhost",
                ) as client:
                    self.assertEqual(
                        (await client.post("/edit", json=payload)).status_code, 401
                    )
                    response = await client.post(
                        "/edit",
                        json=payload,
                        headers={"Authorization": "Bearer " + "x" * 40},
                    )
                self.assertEqual(response.content, b"art")
                self.assertEqual(generate.await_count, 1)
                self.assertEqual(generate.await_args.args[2], "offer")

    async def test_requires_chatgpt_login(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, {"CODEX_HOME": directory}),
        ):
            auth = Path(directory) / "auth.json"
            auth.write_text(json.dumps({"auth_mode": "apikey"}))
            with self.assertRaises(ValueError):
                service._require_chatgpt_login()
            auth.write_text(json.dumps({"auth_mode": "chatgpt"}))
            service._require_chatgpt_login()

    async def test_output_conversion(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "output.png"
            Image.new("RGB", (100, 180), "white").save(path)
            with Image.open(BytesIO(service._output_jpeg(path))) as image:
                self.assertEqual((image.format, image.size), ("JPEG", service.SIZE))

    async def test_codex_exec_uses_attached_images_without_api_key(self):
        async def launch(*args, **kwargs):
            self.assertEqual(args[:2], ("codex", "exec"))
            self.assertIn("--image", args)
            self.assertNotIn("OPENAI_API_KEY", kwargs["env"])
            directory = Path(args[args.index("--cd") + 1])
            self.assertEqual((directory / "offer.txt").read_text(), "offer")
            Image.new("RGB", (100, 180), "white").save(directory / "output.png")
            process = unittest.mock.Mock()
            process.wait = AsyncMock(return_value=0)
            process.returncode = 0
            return process

        async def run_inline(function, *args):
            return function(*args)

        with (
            patch.object(service.asyncio, "to_thread", side_effect=run_inline),
            patch.object(service, "_require_chatgpt_login"),
            patch.object(service.asyncio, "create_subprocess_exec", side_effect=launch),
            patch.dict(os.environ, {"OPENAI_API_KEY": "should-not-propagate"}),
        ):
            result = await service.generate(b"template", b"photo", "offer")
        with Image.open(BytesIO(result)) as image:
            self.assertEqual(image.size, service.SIZE)
