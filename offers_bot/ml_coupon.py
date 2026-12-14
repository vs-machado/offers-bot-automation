from __future__ import annotations

import re

from backend.app.core.ml_coupon import (
    ML_COUPON_PAGE_HOSTS as ML_COUPON_PAGE_HOSTS,
    ML_COUPON_PROMOTION_LINK as ML_COUPON_PROMOTION_LINK,
    ML_SEC_PATH_RE as ML_SEC_PATH_RE,
    ML_SHORT_HOSTS as ML_SHORT_HOSTS,
    ML_SOCIAL_LIST_PATH_RE as ML_SOCIAL_LIST_PATH_RE,
    normalize_coupon_promotion_link as normalize_coupon_promotion_link,
)

_SOURCE_LINK_RE = re.compile(
    r"https?://[^\s<>()]+|(?<![\w@])(?:[a-z0-9-]+\.)+[a-z]{2,63}/[^\s<>()]+",
    re.IGNORECASE,
)


def strip_coupon_source_links(text: str) -> str:
    """Strip full web URLs and bare domain/path links that clients can auto-link."""
    return _SOURCE_LINK_RE.sub("", text)
