"""Validate opt-in settings and normalize the official Shopee product feed."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
import re
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

if TYPE_CHECKING:
    from offers_bot.parser import Offer

CONFIG_TYPE = "shopee_source"
SOURCE_ID = "shopee-api"
ADMISSION_LIMIT = 3
MAX_SEARCHES = 5

Decision = Literal[
    "eligible",
    "invalid_product",
    "invalid_price",
    "price_range",
    "invalid_discount",
    "below_discount",
    "duplicate",
    "poll_limit",
]


class ShopeeSearch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    keyword: str = Field(min_length=3, max_length=80)
    minimum_discount: int = Field(default=20, ge=1, le=90)


class ShopeeSourceSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    enabled: bool = False
    debug_mode: bool = False
    keyword: str = Field(default="", max_length=80)
    minimum_discount: int = Field(default=20, ge=1, le=90)
    searches: list[ShopeeSearch] | None = Field(default=None, max_length=MAX_SEARCHES)

    @property
    def configured_searches(self) -> list[ShopeeSearch]:
        """Use the saved list, falling back to the old single-search setting."""
        if self.searches is not None:
            return self.searches
        if len(self.keyword) >= 3:
            return [
                ShopeeSearch(
                    keyword=self.keyword, minimum_discount=self.minimum_discount
                )
            ]
        return []

    @model_validator(mode="after")
    def validate_searches(self):
        searches = self.configured_searches
        if self.enabled and not searches:
            raise ValueError("Adicione uma busca para ativar a coleta da Shopee.")
        if len({search.keyword.casefold() for search in searches}) != len(searches):
            raise ValueError("Não repita termos de busca da Shopee.")
        return self


@dataclass(frozen=True)
class ShopeeSourceOffer:
    offer: Offer
    product_key: str
    price: Decimal
    image_url: str | None


class ShopeeDebugItem(BaseModel):
    title: str | None
    price_min: str | None
    price_max: str | None
    discount: str | None
    url: str | None
    decision: Decision


class ShopeeDebugRun(BaseModel):
    observed_at: datetime
    keyword: str
    minimum_discount: int
    matching_destinations: int
    provider_error: bool = False
    items: list[ShopeeDebugItem] = Field(default_factory=list)


def parse_product(node: dict, minimum_discount: int) -> ShopeeSourceOffer | None:
    """Reject unknown prices, price ranges, malformed links and weak discounts."""
    return evaluate_product(node, minimum_discount)[0]


def evaluate_product(
    node: object, minimum_discount: int
) -> tuple[ShopeeSourceOffer | None, ShopeeDebugItem]:
    """Apply the production source filter and explain each rejection for debug."""
    from offers_bot.parser import Offer, PLATFORM_SHOPEE

    fields = node if isinstance(node, dict) else {}
    shop, item = (str(fields.get(field, "")) for field in ("shopId", "itemId"))
    valid_ids = all(re.fullmatch(r"[1-9][0-9]{0,18}", value) for value in (shop, item))
    name = fields.get("productName")
    title = " ".join(name.split())[:180] if isinstance(name, str) else ""
    url = f"https://shopee.com.br/product/{shop}/{item}" if valid_ids else None
    result = ShopeeDebugItem(
        title=title or None,
        price_min=_numeric_label(fields.get("priceMin")),
        price_max=_numeric_label(fields.get("priceMax")),
        discount=_numeric_label(fields.get("priceDiscountRate")),
        url=url,
        decision="invalid_product",
    )

    def reject(decision: Decision):
        result.decision = decision
        return None, result

    if not url or not title:
        return reject("invalid_product")
    try:
        price = Decimal(result.price_min or "")
        highest = Decimal(result.price_max or "")
        if not all(
            value.is_finite() and 0 < value <= Decimal("999999.99")
            for value in (price, highest)
        ):
            return reject("invalid_price")
        if price != highest:
            return reject("price_range")
        if price != price.quantize(Decimal("0.01")):
            return reject("invalid_price")
    except InvalidOperation:
        return reject("invalid_price")
    try:
        discount = Decimal(result.discount or "")
        if not discount.is_finite() or not 0 <= discount <= 100:
            return reject("invalid_discount")
    except InvalidOperation:
        return reject("invalid_discount")
    if discount < minimum_discount:
        return reject("below_discount")

    price = price.quantize(Decimal("0.01"))
    price_label = "R$ " + f"{price:,.2f}".translate(str.maketrans(",.", ".,"))
    image = fields.get("imageUrl")
    # Feed images are only accepted from Shopee's CDN, without query or redirect URLs.
    if not isinstance(image, str) or not re.fullmatch(
        r"https://[a-z0-9.-]+\.susercontent\.com/file/[a-zA-Z0-9_./-]{1,400}", image
    ):
        image = None
    result.decision = "eligible"
    return ShopeeSourceOffer(
        Offer(
            title,
            url,
            title,
            price_label,
            None,
            None,
            None,
            None,
            False,
            platform=PLATFORM_SHOPEE,
        ),
        f"SHOPEE:{shop}:{item}",
        price,
        image,
    ), result


def _numeric_label(value: object) -> str | None:
    text = str(value).strip() if isinstance(value, (str, int, float, Decimal)) else ""
    return text if re.fullmatch(r"[+\-0-9.eE]{1,32}", text) else None
