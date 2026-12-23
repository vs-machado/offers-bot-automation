"""Caption cleanup for the Urubu #17 WhatsApp feed."""

import re

import httpx

GROUP = "Urubu das promoções #17"
_EMOJI = re.compile(
    r"[\U0001F000-\U0001FAFF\u2600-\u27BF\u2300-\u23FF\u2B00-\u2BFF]|.\ufe0f"
)
_DETAILS = re.compile(
    r"https?://|www\.|[%$]|\d[.,]\d{2}\b|\b(?:cupom|cupons|off|desconto|frete|cashback|resgate|código|pix)\b",
    re.I,
)
_PRICE = re.compile(
    r"^(?:de|por|a partir de|em|até)?\s*(?:r\$|\d+[.,]\d{2}\b|\d+\s*(?:x|%|\|))", re.I
)


_PRODUCT_QUANTITY = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(?:mg|g|kg|ml|l|mm|cm|m|unidades?|peças?|pol(?:egadas?)?)\b"
    r"|\b\d+\s*[x×]\s*\d+"
    r"|\b(?:kit|pack|pacote|caixa|leve|pague|com)\s+(?:de\s+)?\d+\b",
    re.I,
)


def clean_caption(group: str, body: str) -> str:
    """Drop an isolated emoji teaser only when a product line follows."""
    if group != GROUP:
        return body
    parts = re.split(r"\r?\n[ \t]*\r?\n", body.lstrip(), maxsplit=1)
    if len(parts) != 2:
        return body
    intro, rest = parts
    if (
        "\n" in intro
        or not _EMOJI.match(intro.lstrip("*_~"))
        or _DETAILS.search(intro)
        or _PRODUCT_QUANTITY.search(intro)
        or re.match(r"^\s*\d", _EMOJI.sub("", intro).strip("*_~ "))
    ):
        return body
    title = rest.lstrip().partition("\n")[0].strip("*_~ \r")
    if (
        not title
        or _PRICE.match(title)
        or _DETAILS.search(title)
        or _EMOJI.match(title)
        or len(title.split()) < 2
    ):
        return body
    return rest.lstrip()


_SHORT = re.compile(r"https://amzn\.divulgador\.link/[a-zA-Z0-9_-]{1,80}")
_PRODUCT = re.compile(
    r"https://(?:www\.)?amazon\.com\.br/dp/([A-Z0-9]{10})/?(?:[?#].*)?"
)


async def expand_products(group: str, body: str) -> str:
    """Accept direct Amazon Brazil product redirects only, without following them."""
    if group != GROUP or "amzn.divulgador.link/" not in body:
        return body
    tokens = re.compile(r"https?://[^\s<>()]+")
    urls = dict.fromkeys(url for url in tokens.findall(body) if _SHORT.fullmatch(url))
    replacements = {}
    async with httpx.AsyncClient(timeout=4, follow_redirects=False) as client:
        for url in list(urls)[:5]:
            try:
                async with client.stream("GET", url) as response:
                    product = _PRODUCT.fullmatch(response.headers.get("location", ""))
                    if response.is_redirect and product:
                        replacements[url] = "https://www.amazon.com.br/dp/" + product[1]
            except httpx.HTTPError:
                continue
    return tokens.sub(lambda m: replacements.get(m[0], m[0]), body)


def preserve_title(group: str, body: str, title: str | None) -> str | None:
    """Restore a dropped leading number when the rest of the title matches exactly."""
    if group == GROUP and title:
        first = body.lstrip().partition("\n")[0].strip("*_~ \r")
        match = re.fullmatch(r"[1-9]\d{0,2}\s+(.+)", first)
        if match and match[1].casefold() == title.casefold():
            return first
    return title
