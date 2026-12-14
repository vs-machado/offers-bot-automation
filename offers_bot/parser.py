from __future__ import annotations

import logging
import asyncio
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from .llm_parser import parse_with_llm, parse_with_llm_async
from .source_cleanup import clean_source_advertising
from .magalu import SHORT_HOSTS, is_magalu_url, resolve_product_url, valid_url
from .ml_coupon import (
    ML_COUPON_PAGE_HOSTS,
    ML_SEC_PATH_RE,
    ML_SHORT_HOSTS,
    normalize_coupon_promotion_link,
)


URL_RE = re.compile(r"https?://[^\s<>()]+", re.IGNORECASE)
ML_HOST_RE = re.compile(r"(^|\.)mercadolivre\.com\.br$|(^|\.)meli\.la$", re.IGNORECASE)
ML_COUPON_HEADER_RE = re.compile(
    r"\bcup(?:om|ons)\s+(?:(?:do|no)\s+)?mercado\s+livre\b", re.IGNORECASE
)
ML_COUPON_HEADING_RE = re.compile(
    rf"^[^\w]*(?:(?:novos?|lista\s+de)\s+)?{ML_COUPON_HEADER_RE.pattern}",
    re.IGNORECASE,
)
ML_COUPON_REDEEM_RE = re.compile(
    rf"(^|;)[^\w;\n]*resgate[ \t]+aqui[ \t]*:[ \t]*(?:\r?\n[ \t]*)?({URL_RE.pattern})",
    re.IGNORECASE | re.MULTILINE,
)
DISCOUNT_LINE_RE = re.compile(r"\d+%\s*(?:OFF|desconto)", re.IGNORECASE)
R_DISCOUNT_LINE_RE = re.compile(r"R\$\s*\d+(?:[\d.,]*)\s+OFF", re.IGNORECASE)
REDEMPTION_TUTORIAL_RE = re.compile(
    r"^[^\w\n]*(?:tutorial|passo a passo)\s+(?:para|de)\s+(?:o\s+)?resgate\b",
    re.IGNORECASE | re.MULTILINE,
)
AMAZON_HOST_RE = re.compile(
    r"(^|\.)amazon\.com\.br$|(^|\.)amzn\.to$|(^|\.)link\.amazon$", re.IGNORECASE
)
SHOPEE_HOST_RE = re.compile(
    r"(^|\.)shopee\.com\.br$|(^|\.)s\.shopee\.com\.br$", re.IGNORECASE
)
ALIEXPRESS_HOST_RE = re.compile(
    r"(^|\.)aliexpress\.com$|(^|\.)aliexpress\.com\.br$|(^|\.)s\.click\.aliexpress\.com$",
    re.IGNORECASE,
)
ALIEXPRESS_PROD_ID_RE = re.compile(r"/item/(\d+)\.html", re.IGNORECASE)
ALIEXPRESS_PROD_IDS_RE = re.compile(r"[?&]productIds=(\d+)")
PLATFORM_MERCADO_LIVRE = "mercado_livre"
PLATFORM_AMAZON = "amazon"
PLATFORM_SHOPEE = "shopee"
PLATFORM_ALIEXPRESS = "aliexpress"
PLATFORM_KABUM = "kabum"
PLATFORM_MAGALU = "magalu"
ML_ID_RE = re.compile(r"\bMLB-?\d{6,13}\b", re.IGNORECASE)
SHOPEE_ID_RE = re.compile(
    r"-i\.(\d+)\.(\d+)(?:[/?#]|$)|/opaanlp/(\d+)/(\d+)(?:[/?#]|$)|/product/(\d+)/(\d+)(?:[/?#]|$)",
    re.IGNORECASE,
)
PRICE_RE = re.compile(r"R\$\s?((?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{2})?)", re.IGNORECASE)
PROMO_PRICE_RE = re.compile(
    r"\bpor\s*:?\s*R\$\s*((?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{2})?)", re.IGNORECASE
)
STANDALONE_PRICE_RE = re.compile(
    rf"^[^\w\n$]*(?:pre[cç]o[ \t]*:[ \t]*)?{PRICE_RE.pattern}"
    r"(?:[ \t]*[-–—]?[ \t]*(?:no[ \t]+pix|pix|[àa][ \t]+vista|sem[ \t]+juros|"
    r"(?:pre[cç]o[ \t]+)?na[ \t]+finaliza[cç][aã]o)\)?)?[^\w\n]*$",
    re.IGNORECASE,
)
CARD_PRICE_RE = re.compile(
    r"R\$\s?((?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{2})?)\s*(?:no\s+cartão|parcelado|em\s+até|no\s+cartao)",
    re.IGNORECASE,
)
INSTALLMENT_RE = re.compile(
    r"\b(\d{1,2})\s*x\s*(?:de\s+(?:R\$\s*)?[\d.,]+\s+)?sem\s+juros\b", re.IGNORECASE
)
TITLE_QUANTITY_RE = re.compile(r"^([1-9][0-9]*\s*[x×])\s+(?=\w)", re.IGNORECASE)
FREE_SHIPPING_RE = re.compile(
    r"^[^\w\n]*(?:com\s+)?(frete\s+gr[áa]tis\b.*)$", re.IGNORECASE
)
COUPON_RE = re.compile(
    r"(?:^|\n)\s*(?:[^\w\s]\s*)*(?:[🎟️]\s*)?(?:usem?\s+o\s+)?cupom\s*:\s*([^\s\n]+)",
    re.IGNORECASE,
)
INLINE_COUPON_RE = re.compile(
    r"(?:^|\s|-)(?:usem?\s+o\s+)?cup(?:om|ons)\s*:\s*[^\s\n]+", re.IGNORECASE
)
COUPON_CODE_RE = re.compile(r"\*+([A-Za-z0-9]{4,})\*+|\b([A-Za-z0-9]{4,})\b")
MELI_PLUS_RE = re.compile(
    r"\b(?:para\s+(?:(?:clientes?|assinantes?)\s+(?:do\s+)?)?|"
    r"(?:s[oó]|somente|apenas|exclusiv[oa]s?)\s+(?:para\s+)?"
    r"(?:(?:clientes?|assinantes?)\s+(?:do\s+)?)?)meli\+(?!\w)",
    re.IGNORECASE,
)
APP_ONLY_RE = re.compile(
    r"^[^\w\n]*((?:s[oó]|somente|apenas|exclusivamente)\s+"
    r"(?:no|pelo)\s+(?:app|aplicativo)\b[^\n]*)",
    re.IGNORECASE | re.MULTILINE,
)
COMPETITOR_SHOPEE_LIVE_RE = re.compile(
    r"\A[^\w\n]*(?:live[ \t]+de[ \t]+ofertas[ \t]+(?:da[ \t]+)?shopee|"
    r"shopee[ \t]+live)[^\w\n]*(?:\n|$)",
    re.IGNORECASE,
)
LEADING_NOISE_RE = re.compile(
    r"^(?:[^\w\n]*)(?:(?:ainda\s+ativo|ativo|aproveita|imperd[ií]vel|oferta|promo[cç][aã]o|corre|urgente)\b[!:\-\s]*)+",
    re.IGNORECASE,
)
TRAILING_NOISE_RE = re.compile(
    r"(?:\s*[-|]\s*)?(?:an[uú]ncio|link\s+do\s+produto|compre\s+aqui|produto|oferta)\s*$",
    re.IGNORECASE,
)
TITLE_TOKEN_RE = re.compile(
    r"\b(?:[A-Za-z]+\d+[A-Za-z\d-]*|\d+(?:[\.,]\d+)?(?:gb|tb|hz|ml|pol|w|v)|i[3579]-\d+[A-Za-z]*|rtx\s*\d{3,4}|ssd|notebook|smartphone|gamer|full\s*hd|oled|intel|amd|nvidia|lenovo|samsung|apple|motorola|philips|electrolux|brastemp|consul|asus|acer|dell|vaio)\b",
    re.IGNORECASE,
)
NOISE_LINE_RE = re.compile(
    r"\b(?:cupom|link\s+do\s+produto|compre\s+aqui|an[uú]ncio|assinantes|ativo|aproveita|imperd[ií]vel|corre|promo[cç][aã]o|cuide\s+tamb[ée]m|o\s+que\s+voc[êe]\s+achou|amiguinhos?|patas)\b",
    re.IGNORECASE,
)
PROMO_LINE_RE = re.compile(
    r"\b(?:hoje|amanh[aã]|come[cç]a|comeca|carrinho|oferta(?:s)?|prepara|tempo\s+limitado|pre[cç]o\s+baixo|loja\s+oficial|entrega\s+full|v[aá]lido)\b|\b\d{1,2}h\b",
    re.IGNORECASE,
)
COUPON_STATUS_RE = re.compile(
    r"\b(?:esgot\w*|acab\w*|encerr\w*|expir\w*|ativo\w*)\b", re.IGNORECASE
)
PRICE_STOCK_NOTICE_RE = re.compile(
    r"\b(?:"
    r"(?:(?:ofertas?|promo[cç][aã]o|promo[cç][oõ]es|pre[cç]os?|valores?|estoques?)\s+)?"
    r"sujeit[ao]s?\s+[àa]\s+(?:altera[cç][aã]o|disponibilidade|estoque)"
    r"|(?:pre[cç]os?|valores?|estoques?)\s+(?:e\s+(?:pre[cç]os?|estoques?)\s+)?"
    r"(?:podem?\s+(?:sofrer\s+altera[cç][oõ]es|variar|mudar)|"
    r"(?:sujeit[ao]s?|sujeitos)\s+[àa]\s+altera[cç][aã]o)"
    r"|(?:enquanto\s+durarem?|at[ée]\s+durarem?)\s+(?:os?\s+)?estoques?"
    r")\b.*$",
    re.IGNORECASE,
)
SHOPEE_EXPLICIT_PRODUCT_LABEL_RE = re.compile(
    r"^[^\w\n]*(?:link[ \t]+(?:do[ \t]+)?(?:produto|carrinho)\b[ \t]*:?|"
    r"(?:produto|carrinho)[ \t]*:)",
    re.IGNORECASE | re.MULTILINE,
)
FINALIZATION_RE = re.compile(r"\bfinaliza(?:c|ç)[aã]o\b|\bfinalizacao\b", re.IGNORECASE)


@dataclass(frozen=True)
class Offer:
    original_text: str
    url: str
    title: str | None
    price: str | None
    card_price: str | None
    installment_info: str | None
    shipping_info: str | None
    coupon: str | None
    meli_plus_only: bool
    platform: str = ""
    all_urls: tuple[str, ...] = ()
    llm_result: dict | None = None
    llm_product: dict | None = None
    raw_text: str = ""
    ml_coupon_only: bool = False


def extract_offers(text: str) -> list[Offer]:
    """Resolve approved Magalu short links, then extract offers with LLM/regex fallback."""
    if COMPETITOR_SHOPEE_LIVE_RE.match(text.strip()):
        return []
    text = expand_magalu_short_links(text)
    return _extract_offers(text, parse_with_llm(text))


async def extract_offers_async(
    text: str, *, nvidia_models: tuple[str, str] | None = None
) -> list[Offer]:
    """Resolve short links off-loop before async LLM parsing and regex fallback."""
    if COMPETITOR_SHOPEE_LIVE_RE.match(text.strip()):
        return []
    text = await asyncio.to_thread(expand_magalu_short_links, text)
    result = (
        await parse_with_llm_async(text)
        if nvidia_models is None
        else await parse_with_llm_async(text, nvidia_models=nvidia_models)
    )
    return _extract_offers(text, result)


def expand_magalu_short_links(text: str) -> str:
    """Expand recognized shorteners before parsing; leave failed links unsupported.

    Only approved HTTPS redirect chains ending at Magalu are accepted. Process
    each unique URL once and cap network work to five URLs per source message.
    """
    urls = dict.fromkeys(clean_offer_url(url) for url in URL_RE.findall(text))
    candidates = [url for url in urls if valid_url(url, SHORT_HOSTS)][:5]
    replacements = {}
    for url in candidates:
        try:
            resolved = resolve_product_url(url)
        except (ValueError, RuntimeError, httpx.HTTPError):
            logging.getLogger(__name__).warning("Could not resolve Magalu short link")
            continue
        replacements[url] = resolved

    def replace_url(match: re.Match) -> str:
        raw = match.group()
        clean = clean_offer_url(raw)
        return (
            raw.replace(clean, replacements[clean], 1) if clean in replacements else raw
        )

    return URL_RE.sub(replace_url, text)


def is_coupon_redemption_tutorial(text: str) -> bool:
    """Recognize discount bulletins with source-provided redemption steps."""
    heading = text.partition("\n")[0]
    return bool(
        re.search(r"\bcup(?:om|ons)\b", heading, re.IGNORECASE)
        and (DISCOUNT_LINE_RE.search(heading) or R_DISCOUNT_LINE_RE.search(heading))
        and REDEMPTION_TUTORIAL_RE.search(text)
    )


def _extract_offers(text: str, llm_res: dict | None) -> list[Offer]:
    """Extract at most one offer per message, keeping its supported URLs together."""
    logger = logging.getLogger(__name__)
    raw_text = text
    ml_coupon_urls = _ml_coupon_short_urls(text)
    source_urls = tuple(
        dict.fromkeys(clean_offer_url(url) for url in URL_RE.findall(text))
    )
    ml_urls = [url for url in source_urls if is_mercado_livre_url(url)]
    ml_product_urls = [url for url in ml_urls if extract_ml_ids(url)]
    has_product_label = bool(
        re.search(
            rf"\blink[ \t]+do[ \t]+produto[ \t]*:\s*{URL_RE.pattern}",
            text,
            re.IGNORECASE,
        )
    )
    first_line = re.split(r"[\n;]", text.strip(), maxsplit=1)[0]
    is_ml_bulletin = bool(ML_COUPON_HEADING_RE.match(first_line)) or (
        bool(ml_urls)
        and not any(
            is_supported_offer_url(url) for url in source_urls if url not in ml_urls
        )
        and (
            (llm_res or {}).get("classification") == "coupon"
            or bool(
                re.search(
                    r"\bOFF\s+em\s+produtos\s+selecionados\b", first_line, re.IGNORECASE
                )
            )
        )
    )
    # Legacy tutorials need their converted link in the original redemption step.
    if (
        is_ml_bulletin
        and not ml_product_urls
        and not has_product_label
        and (ml_coupon_urls or not is_coupon_redemption_tutorial(text))
    ):
        coupon_urls = [
            url
            for url in ml_urls
            if url in ml_coupon_urls
            or (
                not is_ml_coupon_short_url(url)
                and (valid_url(url, frozenset({"meli.la"})) or _is_ml_coupon_page(url))
            )
        ]
        if coupon_urls or not source_urls:
            return [
                Offer(
                    original_text=text.strip(),
                    url=coupon_urls[0]
                    if coupon_urls
                    else "https://www.mercadolivre.com.br/cupons",
                    title="Cupom Mercado Livre",
                    price=None,
                    card_price=None,
                    installment_info=None,
                    shipping_info=None,
                    coupon=extract_coupon(text.replace(";", "\n")),
                    meli_plus_only=is_meli_plus_only(text),
                    platform=PLATFORM_MERCADO_LIVRE,
                    all_urls=tuple(coupon_urls),
                    llm_result=llm_res
                    if llm_res and llm_res.get("classification") == "coupon"
                    else {"classification": "coupon"},
                    raw_text=raw_text.strip(),
                    ml_coupon_only=True,
                )
            ]
        return []
    cleaned_text = clean_source_advertising(
        text,
        [] if ml_coupon_urls else (llm_res or {}).get("source_advertising_spans", []),
    )
    raw_urls = {
        clean_offer_url(url)
        for url in URL_RE.findall(raw_text)
        if is_supported_offer_url(clean_offer_url(url))
    }
    cleaned_urls = {
        clean_offer_url(url)
        for url in URL_RE.findall(cleaned_text)
        if is_supported_offer_url(clean_offer_url(url))
    }
    removed_urls = raw_urls - cleaned_urls
    if removed_urls:
        logger.warning(
            "Advertising cleanup removed supported offer URLs: %s",
            ", ".join(sorted(removed_urls)),
        )
    text = cleaned_text

    if llm_res:
        logger.info(
            "LLM parsing successful: classification=%s", llm_res.get("classification")
        )
    else:
        logger.info("LLM parsing failed or disabled. Using fallback regex parser.")

    llm_product_map: dict[str, dict] = {}
    llm_product_key_map: dict[str, dict] = {}
    llm_title = None
    llm_price = None
    llm_card_price = None
    llm_installment = None
    llm_coupon = None

    if llm_res and llm_res.get("classification") == "product":
        products = llm_res.get("products", [])
        if isinstance(products, list):
            for prod in products:
                if not isinstance(prod, dict):
                    continue
                for url in prod.get("urls", []):
                    if url and isinstance(url, str):
                        llm_product_map[url] = prod
                        for key in product_match_keys(url):
                            llm_product_key_map.setdefault(key, prod)
            if not llm_product_map:
                first = (
                    products[0] if products and isinstance(products[0], dict) else {}
                )
                llm_title = first.get("title") or None
                llm_price = first.get("price") or None
                llm_card_price = first.get("card_price") or None
                llm_installment = first.get("installment_info") or None
                llm_coupon = first.get("coupon") or None
        else:
            prod = llm_res.get("product", {})
            if not isinstance(prod, dict):
                prod = {}
            llm_title = prod.get("title") or None
            llm_price = prod.get("price") or None
            llm_card_price = prod.get("card_price") or None
            llm_installment = prod.get("installment_info") or None
            llm_coupon = prod.get("coupon") or None

    seen_urls: set[str] = set()

    found_urls = []
    for url in URL_RE.findall(text):
        clean_url = clean_offer_url(url)
        if not is_supported_offer_url(clean_url):
            continue
        if is_ml_coupon_short_url(clean_url) and clean_url not in ml_coupon_urls:
            continue
        if clean_url in seen_urls:
            continue
        seen_urls.add(clean_url)
        found_urls.append(clean_url)

    if not found_urls:
        return []

    def _offer_attrs(url: str):
        matched = llm_product_map.get(url)
        if not matched:
            for key in product_match_keys(url):
                matched = llm_product_key_map.get(key)
                if matched:
                    break
        if matched:
            return (
                matched.get("title") or None,
                matched.get("price") or None,
                matched.get("card_price") or None,
                matched.get("installment_info") or None,
                matched.get("coupon") or None,
                matched,
            )
        return (
            llm_title,
            llm_price,
            llm_card_price,
            llm_installment,
            llm_coupon,
            None,
        )

    if (
        all(is_shopee_url(url) for url in found_urls)
        and "resgate" in text.lower()
        and SHOPEE_EXPLICIT_PRODUCT_LABEL_RE.search(text)
        and _shopee_product_candidate(text, found_urls) is None
    ):
        logger.warning(
            "Shopee message advertises a product link but no product URL was found; "
            "skipping coupon-only fallback"
        )
        return []

    primary_url = pick_shopee_resgate_offer_url(text, found_urls) or next(
        (url for url in found_urls if url not in ml_coupon_urls), found_urls[0]
    )
    if primary_url in ml_coupon_urls:
        return []

    _t, _p, _cp, _ins, _co, _prod = _offer_attrs(primary_url)
    return [
        Offer(
            original_text=text.strip(),
            url=primary_url,
            title=select_product_title(text, _t),
            price=_p
            if _p and len(found_urls) > 1
            else extract_price(text, parsed_price=_p),
            card_price=_cp if _cp is not None else extract_card_price(text),
            installment_info=_ins
            if _ins is not None
            else extract_installment_info(text),
            shipping_info=extract_shipping_info(text),
            coupon=_co if _co is not None else extract_coupon(text),
            meli_plus_only=is_meli_plus_only(text),
            platform=detect_platform(primary_url) or "",
            all_urls=tuple(found_urls),
            llm_result=llm_res,
            llm_product=_prod,
            raw_text=raw_text.strip(),
        )
    ]


def _shopee_product_candidate(text: str, found_urls: list[str]) -> str | None:
    product_urls = [u for u in found_urls if is_shopee_product_url(u)]
    if product_urls:
        return product_urls[0]

    for label in SHOPEE_EXPLICIT_PRODUCT_LABEL_RE.finditer(text):
        remainder = text[label.end() :]
        same_line, _, following = remainder.partition("\n")
        # A label may own a URL on its line or the next nonblank line, but
        # never a URL from another labeled section such as "Resgate cupom".
        candidate_line = same_line.strip(" \t\r*_:") or next(
            (line for line in following.splitlines() if line.strip()), ""
        )
        match = URL_RE.search(candidate_line)
        if match and not re.search(r"\w", candidate_line[: match.start()]):
            url = clean_offer_url(match.group())
            if url in found_urls:
                return url
    return None


def pick_shopee_resgate_offer_url(text: str, found_urls: list[str]) -> str | None:
    """Choose the product link when a Shopee message also carries a coupon link.

    Short Shopee links do not expose product ids without a network redirect, so
    explicit labels near each URL are the primary signal. Coupon-only bulletins
    use the first URL as their primary link and keep all redemption links.
    """
    if len(found_urls) < 2 or not all(is_shopee_url(u) for u in found_urls):
        return None
    if "resgate" not in text.lower():
        return None

    return _shopee_product_candidate(text, found_urls)


def clean_offer_url(url: str) -> str:
    clean_url = url.rstrip(".,;:!?)\"]}'")
    try:
        parsed = urlparse(clean_url)
    except ValueError:
        return clean_url
    if parsed.netloc.lower() == "meli.la":
        short_id_match = re.match(r"/([A-Za-z0-9]{7})", parsed.path)
        if short_id_match:
            return f"{parsed.scheme}://{parsed.netloc}/{short_id_match.group(1)}"
    return clean_url


def url_match_key(url: str) -> str:
    """Normalize hosts and paths so LLM URL variants can match source URLs."""
    candidate = clean_offer_url(url)
    try:
        parsed = urlparse(candidate if "://" in candidate else f"https://{candidate}")
    except ValueError:
        return candidate.lower()
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host == "s.shopee.com.br" or host.endswith(".shopee.com.br"):
        host = "shopee.com.br"
    path = re.sub(r"/+$", "", parsed.path or "").lower()
    return f"{host}{path}"


def is_ml_sec_url(url: str, hosts: frozenset[str]) -> bool:
    """Recognize a bare HTTPS /sec link on an explicitly approved host."""
    if "\\" in url or not valid_url(url, hosts):
        return False
    parsed = urlparse(url)
    return bool(
        ML_SEC_PATH_RE.fullmatch(parsed.path)
        and not (parsed.params or parsed.query or parsed.fragment)
    )


def is_ml_coupon_short_url(url: str) -> bool:
    return is_ml_sec_url(url, ML_SHORT_HOSTS)


def _is_ml_coupon_page(url: str) -> bool:
    if not valid_url(url, ML_COUPON_PAGE_HOSTS):
        return False
    parsed = urlparse(url)
    try:
        return bool(
            normalize_coupon_promotion_link(f"https://{parsed.netloc}{parsed.path}")
        )
    except ValueError:
        return False


def _ml_coupon_short_urls(text: str) -> set[str]:
    if not ML_COUPON_HEADER_RE.search(text):
        return set()
    urls = (clean_offer_url(match[2]) for match in ML_COUPON_REDEEM_RE.finditer(text))
    return {url for url in urls if is_ml_coupon_short_url(url)}


def is_mercado_livre_url(url: str) -> bool:
    try:
        parsed = urlparse(url if "://" in url else f"https://{url}")
        return is_ml_coupon_short_url(url) or bool(
            parsed.scheme in {"http", "https"}
            and parsed.username is None
            and ML_HOST_RE.search(parsed.netloc)
            and not any(char.isspace() or char == "\\" for char in url)
        )
    except ValueError:
        return False


def is_amazon_url(url: str) -> bool:
    parsed = urlparse(url if "://" in url else f"https://{url}")
    return bool(parsed.netloc and AMAZON_HOST_RE.search(parsed.netloc))


def is_shopee_url(url: str) -> bool:
    parsed = urlparse(url if "://" in url else f"https://{url}")
    return bool(parsed.netloc and SHOPEE_HOST_RE.search(parsed.netloc))


def is_aliexpress_url(url: str) -> bool:
    parsed = urlparse(url if "://" in url else f"https://{url}")
    return bool(parsed.netloc and ALIEXPRESS_HOST_RE.search(parsed.netloc))


def is_kabum_url(url: str) -> bool:
    """Recognize KaBuM destinations without accepting lookalike or credentialed URLs."""
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        return (
            parsed.scheme in ("http", "https")
            and (host == "kabum.com.br" or host.endswith(".kabum.com.br"))
            and not parsed.username
            and not parsed.password
            and parsed.port in (None, 80, 443)
        )
    except ValueError:
        return False


def detect_platform(url: str) -> str | None:
    if is_mercado_livre_url(url):
        return PLATFORM_MERCADO_LIVRE
    if is_amazon_url(url):
        return PLATFORM_AMAZON
    if is_shopee_url(url):
        return PLATFORM_SHOPEE
    if is_aliexpress_url(url):
        return PLATFORM_ALIEXPRESS
    if is_kabum_url(url):
        return PLATFORM_KABUM
    if is_magalu_url(url):
        return PLATFORM_MAGALU
    return None


def is_shopee_product_url(url: str) -> bool:
    return is_shopee_url(url) and bool(SHOPEE_ID_RE.search(url))


def extract_aliexpress_product_id(url: str) -> str | None:
    match = ALIEXPRESS_PROD_ID_RE.search(url)
    if match:
        return match.group(1)
    match = ALIEXPRESS_PROD_IDS_RE.search(url)
    if match:
        return match.group(1)
    return None


def is_supported_offer_url(url: str) -> bool:
    return detect_platform(url) is not None


def extract_ml_ids(text: str) -> list[str]:
    seen: set[str] = set()
    ids: list[str] = []
    for match in ML_ID_RE.findall(text):
        item_id = match.upper().replace("-", "")
        if item_id not in seen:
            ids.append(item_id)
            seen.add(item_id)
    return ids


def extract_shopee_ids(text: str) -> tuple[str, str] | None:
    match = SHOPEE_ID_RE.search(text)
    if not match:
        return None
    return match.group(1) or match.group(3) or match.group(5), match.group(
        2
    ) or match.group(4) or match.group(6)


def product_match_keys(url: str) -> tuple[str, ...]:
    """Return canonical and marketplace-id keys used to match LLM URL variants."""
    keys = [url_match_key(url)]
    asin_match = re.search(
        r"/(?:dp|gp/product|gp/aw/d)/([A-Z0-9]{10})(?:[/?#]|$)",
        url,
        re.IGNORECASE,
    )
    if asin_match:
        keys.append(f"amazon:{asin_match.group(1).upper()}")
    shopee_ids = extract_shopee_ids(url)
    if shopee_ids:
        keys.append(f"shopee:{shopee_ids[0]}:{shopee_ids[1]}")
    ml_match = ML_ID_RE.search(url)
    if ml_match:
        keys.append(f"ml:{ml_match.group(0).upper().replace('-', '')}")
    aliexpress_id = extract_aliexpress_product_id(url)
    if aliexpress_id:
        keys.append(f"aliexpress:{aliexpress_id}")
    return tuple(dict.fromkeys(keys))


def truncate_title(text: str, limit: int = 180) -> str:
    """Trim long titles at a word boundary instead of cutting words in half."""
    title = re.sub(r"\s+", " ", text).strip()
    if len(title) <= limit:
        return title
    cut = title[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-")
    if not cut:
        cut = title[:limit].rstrip()
    return f"{cut}..."


def normalize_price_label(price: str | None) -> str | None:
    """Make finalization prices explicit without changing ordinary price text."""
    if not price:
        return price
    cleaned = re.sub(r"\s+", " ", price).strip()
    if not FINALIZATION_RE.search(cleaned):
        return cleaned
    match = PRICE_RE.search(cleaned)
    if not match:
        return cleaned
    return f"R$ {match.group(1)} (preço na finalização)"


def select_product_title(text: str, *candidates: str | None) -> str | None:
    """Validate preferred titles and retain explicit counts from their source lines."""
    for candidate in candidates:
        if not candidate:
            continue
        title = URL_RE.sub("", candidate).strip()
        if PRICE_STOCK_NOTICE_RE.search(title):
            title = clean_title_candidate(title)
        if title:
            return truncate_title(_restore_title_quantity(text, title))
    return extract_title(text)


def split_title_quantity(title: str) -> tuple[str, str]:
    """Separate an explicit leading multiplier from the rest of a product title."""
    match = TITLE_QUANTITY_RE.match(title)
    return (match[1], title[match.end() :]) if match else ("", title)


def _title_words(title: str) -> list[str]:
    normalized = unicodedata.normalize("NFKD", title.casefold())
    folded = "".join(char for char in normalized if not unicodedata.combining(char))
    return re.findall(r"[^\W_]+", folded)


def _restore_title_quantity(text: str, title: str) -> str:
    """Restore a missing leading count only when matching source titles agree."""
    if TITLE_QUANTITY_RE.match(title) or not re.search(r"[0-9]\s*[x×]", text, re.I):
        return title
    words = _title_words(title)
    if not words:
        return title

    counts = set()
    for line in text.splitlines():
        quantity, product = split_title_quantity(clean_title_candidate(line))
        source_words = _title_words(product)
        if words == source_words or (
            len(words) > 1 and source_words[: len(words)] == words
        ):
            counts.add("".join(quantity.lower().replace("×", "x").split()))

    if len(counts) == 1 and (quantity := counts.pop()):
        return f"{quantity} {title}"
    return title


def extract_title(text: str) -> str | None:
    """Choose a product-like source line, excluding price and stock disclaimers."""
    best_title = None
    best_score = float("-inf")
    for raw_line in text.splitlines():
        line = clean_title_candidate(raw_line)
        if not line:
            continue
        score = score_title_candidate(line)
        if score > best_score:
            best_score = score
            best_title = truncate_title(line)
    return best_title if best_score >= 0 else None


def clean_title_candidate(text: str) -> str:
    line = URL_RE.sub("", text)
    line = PRICE_STOCK_NOTICE_RE.sub("", line)
    line = INLINE_COUPON_RE.sub("", line)

    # Also remove common promo noise that stays after regex
    lower_line = line.lower()
    if "cupom" in lower_line or "maes" in lower_line or "moedas" in lower_line:
        line = ""

    line = PRICE_RE.sub("", line).replace("R$", "")
    line = INSTALLMENT_RE.sub("", line)
    line = TRAILING_NOISE_RE.sub("", line)
    previous = None
    while line != previous:
        previous = line
        line = LEADING_NOISE_RE.sub("", line).strip()
        line = TRAILING_NOISE_RE.sub("", line).strip()
    line = re.sub(r"^[^\wÀ-ÿ(]+", "", line)
    line = re.sub(r"[^\wÀ-ÿ)]+$", "", line)
    line = re.sub(r"\s+", " ", line).strip()
    if re.fullmatch(r"(?:de|por|link|no\s+pix|[àa]\s+vista)", line, re.IGNORECASE):
        return ""
    return line


def score_title_candidate(line: str) -> int:
    score = 0
    length = len(line)

    if 25 <= length <= 180:
        score += 4
    elif 3 <= length < 25:
        score += 1
    else:
        score -= 3

    if "," in line:
        score += 3
    if re.search(r"\d", line):
        score += 2

    token_hits = TITLE_TOKEN_RE.findall(line)
    score += min(len(token_hits), 6) * 2

    uppercase_words = re.findall(r"\b[A-ZÁÀÂÃÉÊÍÓÔÕÚÇ]{4,}\b", line)
    if (
        length >= 25
        and uppercase_words
        and len(uppercase_words) >= max(2, len(line.split()) // 2)
    ):
        score -= 4

    if NOISE_LINE_RE.search(line):
        score -= 6

    if PROMO_LINE_RE.search(line):
        score -= 8

    if re.fullmatch(r"[^A-Za-zÀ-ÿ0-9]*", line):
        score -= 10

    return score


def extract_price(text: str, *, parsed_price: str | None = None) -> str | None:
    """Prefer an explicit offer price over a price embedded in a title."""
    lines = text.splitlines()
    for pattern in (PROMO_PRICE_RE, STANDALONE_PRICE_RE):
        for line in lines:
            match = pattern.search(line)
            if not match or re.search(r"\b(?:cart[ãa]o|parcelado)\b", line, re.I):
                continue
            price = f"R$ {match.group(1)}"
            if FINALIZATION_RE.search(line):
                return f"{price} (preço na finalização)"
            if re.search(r"\bpix\b", line, re.I):
                return f"{price} no PIX"
            if re.search(r"\bsem juros\b", line, re.I):
                return f"{price} - Sem Juros"
            return price

    if parsed_price:
        return parsed_price

    match = PRICE_RE.search(text)
    if not match:
        return None

    price = f"R$ {match.group(1)}"
    line_start = text.rfind("\n", 0, match.start()) + 1
    line_end = text.find("\n", match.start())
    if line_end == -1:
        line_end = len(text)
    if FINALIZATION_RE.search(text[line_start:line_end]):
        return f"{price} (preço na finalização)"
    # Standardize spacing to "R$ XXX"
    return price


def extract_card_price(text: str) -> str | None:
    for line in text.splitlines():
        match = CARD_PRICE_RE.search(line)
        if match:
            return f"R$ {match.group(1)} no cartão"

        promo_match = PROMO_PRICE_RE.search(line)
        if promo_match and ("cartão" in line.lower() or "parcelado" in line.lower()):
            return f"R$ {promo_match.group(1)} no cartão"

    return None


def extract_installment_info(text: str) -> str | None:
    match = INSTALLMENT_RE.search(text)
    if not match:
        return None
    return f"{match.group(1)}X SEM JUROS"


def extract_shipping_info(text: str) -> str | None:
    """Return the explicit free-shipping line, including any source qualifiers."""
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip(" -:|!\t")
        if not line:
            continue
        match = FREE_SHIPPING_RE.search(line)
        if not match:
            continue
        return URL_RE.sub("", match.group(1)).strip()
    return None


def extract_app_only_note(text: str) -> str | None:
    """Keep an explicit app-only condition in the source's own words."""
    match = APP_ONLY_RE.search(text)
    return URL_RE.sub("", match.group(1)).strip() if match else None


def extract_coupon(text: str) -> str | None:
    best_coupon = None
    best_score = float("-inf")

    for line in text.splitlines():
        lower_line = line.lower()
        has_cupom = "cupom" in lower_line or "cupons" in lower_line
        if not has_cupom and "maes" not in lower_line:
            continue

        # Skip resgate instructions that look like coupons but have no code
        if "resgate" in lower_line and "anúncio" in lower_line:
            continue

        # If line has "cupom" or "cupons", take everything after it.
        # If not (but has "maes"), take the whole line.
        if "cupom" in lower_line:
            coupon_segment = line[lower_line.index("cupom") :]
        elif "cupons" in lower_line:
            if ":" not in lower_line:
                continue
            coupon_segment = line[lower_line.index("cupons") :]
        else:
            coupon_segment = line

        codes = extract_coupon_codes(URL_RE.sub("", coupon_segment))
        if codes:
            score = 0
            if ":" in coupon_segment:
                score += 4
            if re.search(r"\busem?\b", line, re.IGNORECASE):
                score += 2
            if any(any(char.isdigit() for char in code) for code in codes):
                score += 2
            if " ou " in coupon_segment.lower():
                score += 1
            if COUPON_STATUS_RE.search(coupon_segment):
                score -= 5
            if score > best_score:
                best_score = score
                best_coupon = " ou ".join(codes)

    if best_coupon and best_score >= 0:
        return best_coupon

    match = COUPON_RE.search(text)
    if match:
        codes = extract_coupon_codes(match.group(1))
        if codes:
            return " ou ".join(codes)

    # Fallback: catch ": CODE" after R$/OFF patterns without "cupom:" prefix
    for line in text.splitlines():
        line = line.strip()
        if re.search(
            r"(?:off|desconto).*:\s*([A-Za-z0-9]{4,})\s*$", line, re.IGNORECASE
        ):
            codes = extract_coupon_codes(line.split(":")[-1])
            if codes:
                return " ou ".join(codes)
        if re.search(r"R\$\s*\d+.*:\s*([A-Za-z0-9]{4,})\s*$", line, re.IGNORECASE):
            codes = extract_coupon_codes(line.split(":")[-1])
            if codes:
                return " ou ".join(codes)

    return None


def extract_coupon_codes(text: str) -> list[str]:
    ignored_tokens = {
        "CUPOM",
        "CUPONS",
        "USE",
        "USEM",
        "O",
        "OU",
        "PARA",
        "CLIENTE",
        "CLIENTES",
        "ASSINANTE",
        "ASSINANTES",
        "EXCLUSIVO",
        "EXCLUSIVA",
        "MELI",
    }
    codes: list[str] = []
    seen: set[str] = set()
    for match in COUPON_CODE_RE.finditer(text):
        code = (match.group(1) or match.group(2) or "").upper()
        if not code or code in ignored_tokens:
            continue
        if any(char.isdigit() for char in code) or len(code) >= 8:
            if code not in seen:
                codes.append(code)
                seen.add(code)
    return codes


def is_meli_plus_only(text: str) -> bool:
    """Check for an explicit Meli+ condition, not just a membership mention."""
    for line in text.splitlines():
        match = MELI_PLUS_RE.search(line)
        if match and not re.search(r"\b(?:n[aã]o|sem)\b", line[: match.start()], re.I):
            return True
    return False
