from __future__ import annotations

import re
from urllib.parse import urlsplit

ML_COUPON_PROMOTION_LINK = "ml_coupon_promotion_link"
ML_SHORT_HOSTS = frozenset({"mercadolivre.com", "www.mercadolivre.com"})
ML_COUPON_PAGE_HOSTS = frozenset({"mercadolivre.com.br", "www.mercadolivre.com.br"})
ML_SEC_PATH_RE = re.compile(r"/sec/[A-Za-z0-9]{7}/?")
ML_SOCIAL_LIST_PATH_RE = re.compile(
    r"/social/[A-Za-z0-9_-]+/lists/([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})/?"
)
_SOURCE_LINK_RE = re.compile(
    r"https?://[^\s<>()]+|(?<![\w@])(?:[a-z0-9-]+\.)+[a-z]{2,63}/[^\s<>()]+",
    re.IGNORECASE,
)


def strip_coupon_source_links(text: str) -> str:
    """Strip full web URLs and bare domain/path links that clients can auto-link."""
    return _SOURCE_LINK_RE.sub("", text)


def normalize_coupon_promotion_link(value: object) -> str:
    """Validate a configured HTTPS promotion link without fetching or expanding it."""
    if not isinstance(value, str):
        raise ValueError("Expected a Mercado Livre coupon promotion link")
    url = value.strip(" ")
    if not url:
        return ""
    error = "Expected a Mercado Livre HTTPS promotion link without parameters"
    if len(url) > 2048 or not url.isascii() or re.search(r"[\x00-\x20\x7f\\?#]", url):
        raise ValueError(error)
    try:
        parsed = urlsplit(url)
    except ValueError:
        raise ValueError(error) from None
    host = (
        parsed.netloc.lower()
    )  # Exact authority: no credentials, ports, or lookalikes.
    path = parsed.path
    if parsed.scheme == "https" and (
        (
            host in ML_SHORT_HOSTS | ML_COUPON_PAGE_HOSTS
            and ML_SEC_PATH_RE.fullmatch(path)
        )
        or (host == "meli.la" and re.fullmatch(r"/[A-Za-z0-9]{7}/?", path))
        or (
            host in ML_COUPON_PAGE_HOSTS
            and (
                path in {"/cupons", "/cupons/", "/ofertas", "/ofertas/"}
                or ML_SOCIAL_LIST_PATH_RE.fullmatch(path)
            )
        )
    ):
        return url
    raise ValueError(error)
