"""Fetch bounded Status references."""

from pathlib import Path
from urllib.parse import urlsplit

import httpx

from backend.worker.storefront_media import MAX_INPUT

# Provider CDNs only. Never follow redirects or fetch arbitrary source URLs.
IMAGE_DOMAINS = (
    "media-amazon.com",
    "ssl-images-amazon.com",
    "mlstatic.com",
    "alicdn.com",
    "aliexpress-media.com",
    "sia-1.aliexpress-media.com",
    "shopee.com.br",
    "shopeemobile.com",
    "mlcdn.com.br",
    "magazineluiza.com.br",
)


def web_url(value: str | None):
    if not isinstance(value, str) or any(c.isspace() or ord(c) < 32 for c in value):
        return None
    try:
        url = urlsplit(value)
        if (
            url.scheme in ("http", "https")
            and url.hostname
            and url.username is None
            and url.password is None
        ):
            return url
    except ValueError:
        pass
    return None


def safe_image_url(value: str | None) -> bool:
    url = web_url(value)
    try:
        return bool(
            url
            and url.scheme == "https"
            and url.port in (None, 443)
            and any(
                url.hostname == domain or url.hostname.endswith("." + domain)
                for domain in IMAGE_DOMAINS
            )
        )
    except ValueError:
        return False


async def download_image(url: str) -> bytes | None:
    """Stream only allowlisted HTTPS images under a fixed byte budget."""
    if not safe_image_url(url):
        return None
    async with httpx.AsyncClient(
        timeout=5,
        trust_env=False,
        follow_redirects=False,
        headers={"Accept-Encoding": "identity"},
    ) as client:
        async with client.stream("GET", url) as response:
            if (
                not response.is_success
                or not response.headers.get("content-type", "")
                .lower()
                .startswith("image/")
                or response.headers.get("content-encoding", "identity").lower()
                != "identity"
            ):
                return None
            body = bytearray()
            async for chunk in response.aiter_raw(chunk_size=64 * 1024):
                if len(body) + len(chunk) > MAX_INPUT:
                    return None
                body.extend(chunk)
            return bytes(body)


TEMPLATE_PATH = Path(__file__).with_name("status_template.png")
