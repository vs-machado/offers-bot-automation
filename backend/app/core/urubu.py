"""Caption cleanup for the Urubu #17 WhatsApp feed."""

import re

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
        or re.search(r"\d", intro)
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
