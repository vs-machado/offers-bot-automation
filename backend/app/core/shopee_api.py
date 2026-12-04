"""Shopee Affiliate Open API transport shared by the API and ingestion worker."""

import hashlib
import json
import time
from collections.abc import Iterator
from typing import Any

import httpx


class ShopeeAPI:
    def __init__(
        self, app_id: str, app_secret: str, client: httpx.Client | None = None
    ):
        self._app_id = app_id
        self._app_secret = app_secret
        self._client = client or httpx.Client(timeout=15)
        self._endpoint = "https://open-api.affiliate.shopee.com.br/graphql"

    def close(self) -> None:
        """Release the API client's HTTP connections."""
        self._client.close()

    def _generate_signature(self, timestamp: int, body: str) -> str:
        factor = f"{self._app_id}{timestamp}{body}{self._app_secret}"
        return hashlib.sha256(factor.encode("utf-8")).hexdigest()

    def _api_request(self, query: str, variables: dict[str, Any] | None = None) -> dict:
        timestamp = int(time.time())
        body = json.dumps(
            {
                "query": query.strip(),
                "variables": variables or {},
                "operationName": None,
            },
            separators=(",", ":"),
        )
        signature = self._generate_signature(timestamp, body)
        response = self._client.post(
            self._endpoint,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"SHA256 Credential={self._app_id},Timestamp={timestamp},Signature={signature}",
            },
            content=body,
        )
        response.raise_for_status()
        result = response.json()
        if result.get("errors"):
            raise RuntimeError(f"Shopee API error: {result['errors']}")
        return result.get("data", {})

    def conversion_pages(self, start: int, end: int) -> Iterator[dict]:
        """Read bounded report pages, preserving the upstream scroll cursor."""
        cursor = None
        seen = set()
        for _ in range(8):
            scroll = f",scrollId:{json.dumps(cursor)}" if cursor else ""
            query = (
                f"{{conversionReport(purchaseTimeStart:{start},purchaseTimeEnd:{end},limit:500{scroll})"
                "{nodes{conversionId utmContent totalCommission orders{orderId orderStatus}}"
                " pageInfo{hasNextPage scrollId}}}"
            )
            page = self._api_request(query)["conversionReport"]
            yield from page["nodes"]
            if not page["pageInfo"]["hasNextPage"]:
                return
            cursor = page["pageInfo"].get("scrollId")
            if not cursor or cursor in seen:
                raise RuntimeError(
                    "Shopee conversion report returned an invalid cursor"
                )
            seen.add(cursor)
        raise RuntimeError("Shopee conversion report exceeds the page limit")

    def search_products(self, keyword: str) -> list[dict]:
        """Fetch one bounded page of affiliate product offers for the opt-in source."""
        query = (
            f"{{productOfferV2(keyword:{json.dumps(keyword)},page:1,limit:20)"
            "{nodes{shopId itemId productName priceMin priceMax priceDiscountRate imageUrl}}}"
        )
        return self._api_request(query)["productOfferV2"]["nodes"][:20]
