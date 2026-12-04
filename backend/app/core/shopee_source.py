"""Validate opt-in settings and normalize the official Shopee product feed."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, model_validator

if TYPE_CHECKING:
    from offers_bot.parser import Offer

CONFIG_TYPE = "shopee_source"
SOURCE_ID = "shopee-api"


class ShopeeSourceSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    enabled: bool = False
    keyword: str = Field(default="", max_length=80)
    minimum_discount: int = Field(default=20, ge=1, le=90)

    @model_validator(mode="after")
    def require_keyword(self):
        if self.enabled and len(self.keyword) < 3:
            raise ValueError("Informe pelo menos 3 caracteres para buscar na Shopee.")
        return self


@dataclass(frozen=True)
class ShopeeSourceOffer:
    offer: Offer
    product_key: str
    price: Decimal
    image_url: str | None


def parse_product(node: dict, minimum_discount: int) -> ShopeeSourceOffer | None:
    """Reject unknown prices, price ranges, malformed links and weak discounts."""
    from offers_bot.parser import Offer, PLATFORM_SHOPEE

    shop, item = (str(node.get(field, "")) for field in ("shopId", "itemId"))
    if not all(re.fullmatch(r"[1-9][0-9]{0,18}", value) for value in (shop, item)):
        return None
    title = " ".join(str(node.get("productName") or "").split())[:180]
    if not title:
        return None
    try:
        price = Decimal(str(node["priceMin"]))
        highest = Decimal(str(node["priceMax"]))
        discount = Decimal(str(node["priceDiscountRate"]))
        if not all(value.is_finite() for value in (price, highest, discount)):
            return None
        if not (
            0 < price <= Decimal("999999.99")
            and price == highest
            and minimum_discount <= discount <= 100
        ):
            return None
        if price != price.quantize(Decimal("0.01")):
            return None
    except (InvalidOperation, KeyError):
        return None
    price = price.quantize(Decimal("0.01"))
    price_label = "R$ " + f"{price:,.2f}".translate(str.maketrans(",.", ".,"))
    url = f"https://shopee.com.br/product/{shop}/{item}"
    image = node.get("imageUrl")
    # Feed images are only accepted from Shopee's CDN, without query or redirect URLs.
    if not isinstance(image, str) or not re.fullmatch(
        r"https://[a-z0-9.-]+\.susercontent\.com/file/[a-zA-Z0-9_./-]{1,400}", image
    ):
        image = None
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
    )
