"""Render bounded, metadata-free WhatsApp Status cards."""

from io import BytesIO
from urllib.parse import urlsplit

import httpx
from PIL import Image, ImageDraw, ImageFont, ImageOps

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
        timeout=5, trust_env=False, follow_redirects=False
    ) as client:
        async with client.stream("GET", url) as response:
            if not response.is_success or not response.headers.get(
                "content-type", ""
            ).startswith("image/"):
                return None
            body = bytearray()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > MAX_INPUT:
                    return None
                body.extend(chunk)
            return bytes(body)


def _line(draw, text, y, size, color):
    text = " ".join(text.split())
    font = ImageFont.load_default(size=size)
    while draw.textlength(text, font=font) > 960:
        text = text[:-2] + "…"
    draw.text((540, y), text, font=font, fill=color, anchor="mm")


def render_status(image: bytes, price: str, coupon: str | None) -> bytes | None:
    """Fit product photo into a 9:16 JPEG; add price and a coupon only when present."""
    if not image or len(image) > MAX_INPUT or not price.strip():
        return None
    try:
        with Image.open(
            BytesIO(image), formats=("JPEG", "PNG", "WEBP", "GIF")
        ) as photo:
            if photo.width * photo.height > 12_000_000:
                return None
            product = ImageOps.contain(
                ImageOps.exif_transpose(photo).convert("RGBA"),
                (960, 1100),
                Image.Resampling.LANCZOS,
            )
        card = Image.new("RGB", (1080, 1920), "#10231e")
        draw = ImageDraw.Draw(card)
        draw.rounded_rectangle((60, 170, 1020, 1320), radius=42, fill="white")
        card.paste(
            product, ((1080 - product.width) // 2, 745 - product.height // 2), product
        )
        _line(draw, price, 1510 if coupon else 1580, 106, "#b5f6ad")
        if coupon and coupon.strip():
            _line(draw, f"Cupom: {coupon}", 1690, 58, "white")
        output = BytesIO()
        card.save(output, "JPEG", quality=89, optimize=True)
        return output.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
