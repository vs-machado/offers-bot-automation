from __future__ import annotations

import logging
import re
from hashlib import sha256
from urllib.parse import parse_qsl, urljoin, urlparse

import httpx

from .models import AffiliateLink, ProductUrlResolver
from .magalu import valid_url
from .ml_coupon import (
    ML_COUPON_PAGE_HOSTS,
    ML_SHORT_HOSTS,
    ML_SOCIAL_LIST_PATH_RE,
    normalize_coupon_promotion_link,
    strip_coupon_source_links,
)
from .parser import (
    Offer,
    extract_ml_ids,
    is_mercado_livre_url,
    is_ml_coupon_short_url,
    is_ml_sec_url,
)

LOGGER = logging.getLogger(__name__)
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
)


class UnsupportedOfferError(RuntimeError):
    """Offer cannot be converted into this account's affiliate link."""


class MercadoLivreClient:
    def __init__(
        self,
        tag: str,
        cookie_header: str,
        csrf_token: str,
        product_url_resolver: ProductUrlResolver | None = None,
        client: httpx.Client | None = None,
        *,
        coupon_promotion_link: object = "",
    ) -> None:
        self._tag = tag
        try:
            self._coupon_promotion_link = normalize_coupon_promotion_link(
                coupon_promotion_link
            )
        except ValueError:
            self._coupon_promotion_link = ""
        self._cookie_header = cookie_header
        self._csrf_token = csrf_token
        self._product_url_resolver = product_url_resolver
        self._client = client or httpx.Client(
            timeout=25,
            follow_redirects=True,
            headers={
                "accept": "application/json, text/plain, */*",
                "accept-language": "pt-BR,pt;q=0.9",
                "content-type": "application/json",
                "origin": "https://www.mercadolivre.com.br",
                "referer": "https://www.mercadolivre.com.br/afiliados/hub",
                "user-agent": _USER_AGENT,
            },
        )

    def ready(self) -> bool:
        return bool(self._tag and self._cookie_header and self._csrf_token)

    def create_coupon_link(self, offer: Offer) -> AffiliateLink:
        """Use only the saved promotion link; never fetch a coupon's source URLs."""
        if not self._coupon_promotion_link:
            raise UnsupportedOfferError(
                "Mercado Livre coupon promotion link is not configured"
            )
        terms = " ".join(
            strip_coupon_source_links(offer.original_text).casefold().split()
        )
        digest = sha256(terms.encode()).hexdigest()
        return AffiliateLink(
            short_url=self._coupon_promotion_link,
            long_url=None,
            origin_url=self._coupon_promotion_link,
            raw_text=None,
            product_key=f"ml-coupon:{digest}",
        )

    def create_link(self, url: str, *, resolve_image: bool = True) -> AffiliateLink:
        """Generate product affiliate links or canonicalize verified coupon lists."""
        if not self.ready():
            raise RuntimeError(
                "Mercado Livre credentials missing: ML_AFFILIATE_TAG, ML_COOKIE_HEADER, ML_CSRF_TOKEN"
            )

        normalized_url = self._normalize_url(url)
        if is_ml_coupon_short_url(normalized_url):
            return self._resolve_coupon_list(normalized_url)
        if not is_mercado_livre_url(normalized_url):
            raise UnsupportedOfferError("Unsupported Mercado Livre URL")
        resolved_url = self._resolve_url(normalized_url)
        image_page_url = resolved_url
        resolved_url = (
            self._resolve_product_url_if_needed(normalized_url, resolved_url)
            or resolved_url
        )
        link = self._create_link_from_product_url(resolved_url)

        image_url = None
        if resolve_image and self._product_url_resolver:
            image_url = self._product_url_resolver.get_image(image_page_url)
            if not image_url:
                image_source_url = self._normalize_url(link.origin_url or resolved_url)
                image_url = self._product_url_resolver.get_image(image_source_url)

        return AffiliateLink(
            short_url=link.short_url,
            long_url=link.long_url,
            origin_url=link.origin_url,
            raw_text=link.raw_text,
            product_key=link.product_key,
            image_url=image_url,
        )

    def _resolve_coupon_list(self, url: str) -> AffiliateLink:
        """Expand an approved short link without credentials or product conversion."""
        for _ in range(5):
            if not is_ml_sec_url(url, ML_SHORT_HOSTS | ML_COUPON_PAGE_HOSTS):
                break
            # Do not inherit cookies, auth, or redirect settings from the API client.
            request = httpx.Request(
                "GET",
                url,
                headers={"accept-language": "pt-BR", "user-agent": _USER_AGENT},
                extensions={"timeout": httpx.Timeout(5).as_dict()},
            )
            response = self._client.send(
                request, auth=None, follow_redirects=False, stream=True
            )
            try:
                location = response.headers.get("location")
                if not response.is_redirect or not location:
                    response.raise_for_status()
                    break
                try:
                    url = urljoin(url, location)
                except ValueError:
                    break
            finally:
                response.close()

            if not valid_url(url, ML_COUPON_PAGE_HOSTS) or "\\" in url:
                continue
            parsed = urlparse(url)
            match = ML_SOCIAL_LIST_PATH_RE.fullmatch(parsed.path)
            if not match:
                continue
            # Strip only observed attribution/app hints. An unknown parameter
            # could change which page the user sees; don't guess its semantics.
            if (
                parsed.params
                or parsed.fragment
                or any(
                    not (
                        (key == "matt_tool" and re.fullmatch(r"[0-9]+", value))
                        or (key == "forceInApp" and value in {"true", "false"})
                    )
                    for key, value in parse_qsl(parsed.query, keep_blank_values=True)
                )
            ):
                break
            canonical_url = f"https://www.mercadolivre.com.br{parsed.path.rstrip('/')}"
            return AffiliateLink(
                short_url=canonical_url,
                long_url=None,
                origin_url=canonical_url,
                raw_text=None,
                product_key=f"ml-list:{match[1].lower()}",
            )

        raise UnsupportedOfferError(
            "Mercado Livre short URL did not lead to a supported list"
        )

    def _create_link_from_product_url(self, resolved_url: str) -> AffiliateLink:
        ids = self._discover_ids(resolved_url)
        if not ids:
            raise RuntimeError(
                f"Could not find Mercado Livre item id in URL/page: {resolved_url}"
            )

        item_id = ids[0]
        item_add_to_list = ids[-1]
        product_key = ":".join(ids)
        payload = {
            "itemId": item_id,
            "itemAddToList": item_add_to_list,
            "tag": self._tag,
            "type": "product",
            "urls": [self._strip_scheme(resolved_url)],
            "extraCommission": "false",
        }

        response = self._client.post(
            "https://www.mercadolivre.com.br/affiliate-program/api/v2/affiliates/createLink",
            headers={
                "cookie": self._cookie_header,
                "x-csrf-token": self._csrf_token,
            },
            json=payload,
        )
        response.raise_for_status()
        data = response.json()
        urls = data.get("urls") or []
        if not urls or not urls[0].get("short_url"):
            first_error = urls[0] if urls else {}
            if first_error.get("error_code") == 111 and self._product_url_resolver:
                product_url = self._product_url_resolver.resolve(resolved_url)
                if product_url and product_url != resolved_url:
                    return self._create_link_from_product_url(product_url)
            if first_error.get("error_code") == 111:
                raise UnsupportedOfferError(
                    first_error.get("message")
                    or "URL not allowed in affiliates program"
                )
            raise RuntimeError(f"Mercado Livre did not return short_url: {data}")

        first = urls[0]
        return AffiliateLink(
            short_url=first["short_url"],
            long_url=first.get("long_url"),
            origin_url=first.get("origin_url") or resolved_url,
            raw_text=first.get("text"),
            product_key=product_key,
        )

    def _resolve_product_url_if_needed(
        self, original_url: str, resolved_url: str
    ) -> str | None:
        if not self._product_url_resolver:
            return None
        parsed = urlparse(resolved_url)
        if (
            parsed.path.startswith("/social/")
            or "source=affiliate-profile" in resolved_url
        ):
            product_url = self._product_url_resolver.resolve(resolved_url)
            if product_url:
                LOGGER.info(
                    "Resolved affiliate/profile URL to product URL: %s", product_url
                )
                return product_url
        if "meli.la" in original_url and not extract_ml_ids(resolved_url):
            product_url = self._product_url_resolver.resolve(resolved_url)
            if product_url:
                LOGGER.info(
                    "Resolved short affiliate URL to product URL: %s", product_url
                )
                return product_url
        return None

    def _resolve_url(self, url: str) -> str:
        response = self._client.get(url)
        response.raise_for_status()
        return str(response.url)

    def _discover_ids(self, url: str) -> list[str]:
        ids = extract_ml_ids(url)
        if len(ids) >= 2:
            return ids

        try:
            response = self._client.get(url)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            LOGGER.warning("Could not fetch product page for id discovery: %s", exc)
            return ids

        for item_id in extract_ml_ids(response.text):
            if item_id not in ids:
                ids.append(item_id)
            if len(ids) >= 2:
                break
        return ids

    @staticmethod
    def _normalize_url(url: str) -> str:
        if url.startswith("http://") or url.startswith("https://"):
            return url
        return f"https://{url}"

    @staticmethod
    def _strip_scheme(url: str) -> str:
        parsed = urlparse(url)
        return f"{parsed.netloc}{parsed.path}" + (
            f"?{parsed.query}" if parsed.query else ""
        )
