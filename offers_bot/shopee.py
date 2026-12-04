from __future__ import annotations

import logging

import httpx

from backend.app.core.shopee_api import ShopeeAPI

from .models import AffiliateLink
from .parser import extract_shopee_ids

LOGGER = logging.getLogger(__name__)


class ShopeeClient(ShopeeAPI):
    def __init__(
        self,
        app_id: str,
        app_secret: str,
        client: httpx.Client | None = None,
        resolver_client: httpx.Client | None = None,
    ) -> None:
        super().__init__(app_id, app_secret, client)
        self._resolver_client = resolver_client or httpx.Client(
            timeout=25,
            follow_redirects=True,
            headers={
                "user-agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
                ),
            },
        )

    def ready(self) -> bool:
        return bool(self._app_id and self._app_secret)

    def create_link(self, url: str) -> AffiliateLink:
        if not self.ready():
            raise RuntimeError(
                "Shopee credentials missing: SHOPEE_APP_ID, SHOPEE_APP_SECRET"
            )

        normalized_url = self._normalize_url(url)
        resolved_url = self._resolve_url(normalized_url)

        short_url = self.short_link(resolved_url)
        ids = extract_shopee_ids(resolved_url) or extract_shopee_ids(normalized_url)
        if ids:
            shop_id, item_id = ids
            product_key = f"SHOPEE:{shop_id}:{item_id}"
            image_url = self._get_product_image(shop_id, item_id)
        else:
            product_key = f"SHOPEE:CUSTOM:{resolved_url}"
            image_url = None

        return AffiliateLink(
            short_url=short_url,
            long_url=resolved_url,
            origin_url=resolved_url,
            raw_text=None,
            product_key=product_key,
            image_url=image_url,
        )

    def short_link(self, origin_url: str, sub_id: str | None = None) -> str:
        """Create an affiliate short link from an already resolved Shopee URL."""
        query = """
        mutation generateShortLink($input: ShortLinkInput!) {
          generateShortLink(input: $input) {
            shortLink
          }
        }
        """
        link_input = {"originUrl": origin_url}
        if sub_id:
            link_input["subIds"] = [sub_id]

        data = self._api_request(query, {"input": link_input})
        short_url = data.get("generateShortLink", {}).get("shortLink")

        if not short_url:
            raise RuntimeError("Shopee API did not return a short link")
        return short_url

    def close(self) -> None:
        """Release API and link resolver HTTP connections."""
        super().close()
        if self._resolver_client is not self._client:
            self._resolver_client.close()

    def _get_product_image(self, shop_id: str, item_id: str) -> str | None:
        query = f"""
        {{
          productOfferV2(shopId: {shop_id}, itemId: {item_id}, page: 1, limit: 1) {{
            nodes {{
              imageUrl
            }}
          }}
        }}
        """
        try:
            data = self._api_request(query)
            nodes = data.get("productOfferV2", {}).get("nodes", [])
            if nodes:
                image_url = nodes[0].get("imageUrl")
                LOGGER.info("Shopee product image URL: %s", image_url)
                return image_url
        except Exception as exc:
            LOGGER.warning("Failed to fetch Shopee product image: %s", exc)
        return None

    def _resolve_url(self, url: str) -> str:
        try:
            response = self._resolver_client.get(url)
            response.raise_for_status()
            return str(response.url)
        except httpx.HTTPError as exc:
            LOGGER.warning("Could not resolve URL %s: %s", url, exc)
            return url

    @staticmethod
    def _normalize_url(url: str) -> str:
        if url.startswith("http://") or url.startswith("https://"):
            return url
        return f"https://{url}"
