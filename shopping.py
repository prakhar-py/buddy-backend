"""INR offer comparison. A visual match alone never establishes product identity."""

import os
import re
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qs, quote_plus, unquote, urlsplit, urlunsplit

import httpx


class ShoppingError(Exception):
    """Safe for display. Do not return provider request URLs or keys to clients."""


_HOSTS = {
    host: name
    for domain, name in {
        "myntra.com": "Myntra",
        "flipkart.com": "Flipkart",
        "puma.com": "Puma",
        "amazon.in": "Amazon India",
        "ajio.com": "Ajio",
    }.items()
    for host in (domain, "www." + domain)
}
_HOSTS["in.puma.com"] = "Puma"
_CURRENCIES = {"₹", "INR", "RS", "RS."}


def normalize_offer_url(url: str) -> str | None:
    """Keep retailer pages, discarding trackers, arbitrary queries and fragments."""
    if (
        not isinstance(url, str)
        or len(url) > 2048
        or re.search(r"[\s\\\x00-\x1f\x7f]", url)
    ):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = parts.netloc.lower()
    if parts.scheme != "https" or host not in _HOSTS or not parts.path.strip("/"):
        return None
    path = unquote(parts.path).lower()
    if (
        not path.startswith("/")
        or "//" in path
        or "%" in path
        or re.search(r"[\\\x00-\x1f\x7f?#:]", path)
        or re.search(
            r"/(?:\.{1,2}|(?:re)?direct\w*|redir|out|login|signin|search|cart|checkout|gp/redirect\.html)(?:/|$)",
            path,
        )
    ):
        return None
    query = ""
    if _HOSTS[host] == "Flipkart":
        pid = parse_qs(parts.query).get("pid", [""])[0]
        if re.fullmatch("[A-Za-z0-9_-]{1,64}", pid):
            query = "pid=" + pid
    return urlunsplit(("https", host, parts.path, query, ""))


def search_links(product: dict) -> list[dict]:
    """Fallback search pages. These are not price quotes or add-to-cart links."""
    phrase = " ".join(
        str(product.get(field) or "") for field in ("brand", "title", "sku")
    )
    words = re.findall(r"[a-zA-Z0-9]+", phrase)[:20]
    query = " ".join(words)[:180].strip()
    if not query:
        return []
    return [
        {
            "merchant": "Myntra",
            "url": "https://www.myntra.com/" + query.lower().replace(" ", "-"),
        },
        {
            "merchant": "Flipkart",
            "url": "https://www.flipkart.com/search?q=" + quote_plus(query),
        },
    ]


def _money(value):
    return type(value) is int and 0 < value <= 1_000_000_000


def _lens_paise(price):
    if not isinstance(price, dict):
        return None
    currency = str(price.get("currency") or "").strip().upper()
    shown = str(price.get("value") or "").strip()
    marker = re.match(r"^(₹|INR|RS\.?)\s*(?=\d)", shown, re.I)
    if currency and currency not in _CURRENCIES or not currency and not marker:
        return None
    if marker:
        shown = shown[marker.end() :]
    # Drop ranges and malformed amounts rather than quoting an ambiguous price.
    if shown and not re.fullmatch(r"[\d,]+(?:\.\d{1,2})?\s*\*?", shown):
        return None
    raw = str(price.get("extracted_value", shown.rstrip("*").strip())).replace(",", "")
    if not re.fullmatch(r"\d{1,8}(?:\.\d{1,2})?", raw):
        return None
    try:
        amount = int(Decimal(raw) * 100)
    except InvalidOperation:
        return None
    return amount if _money(amount) else None


def _offer(row):
    if not isinstance(row, dict):
        return None
    url = normalize_offer_url(row.get("url") or row.get("link"))
    if not url or str(row.get("currency", "INR")).upper() not in _CURRENCIES:
        return None
    price = (
        row.get("price_paise")
        if "price_paise" in row
        else _lens_paise(row.get("price"))
    )
    if not _money(price) or not isinstance(row.get("title"), str):
        return None
    title = " ".join(row["title"].split())[:240]
    if not title:
        return None
    stock = row.get("in_stock")
    if stock is not None and type(stock) is not bool:
        return None
    sku = str(row.get("sku") or "").strip()
    if len(sku) > 64:
        return None
    return {
        "merchant": _HOSTS[urlsplit(url).netloc],
        "url": url,
        "title": title,
        "sku": sku,
        "price_paise": price,
        "in_stock": stock,
    }


def _code(value):
    code = re.sub(r"[ _-]", "", str(value or "")).upper()
    return (
        code if re.fullmatch(r"[A-Z0-9]{5,32}", code) and re.search(r"\d", code) else ""
    )


def _match(product, offer):
    target = _code(product.get("sku"))
    if not target:
        return "similar"
    if offer["sku"]:
        return "exact_sku" if _code(offer["sku"]) == target else "different_sku"
    # Lens typically has no SKU field. Require an entire style code in the title.
    brand = str(product.get("brand") or "").strip().casefold()
    if brand and brand not in offer["title"].casefold():
        return "similar"
    tokens = re.findall(r"[A-Z0-9]+(?:[-_][A-Z0-9]+)*", offer["title"].upper())
    if any(_code(token) == target for token in tokens):
        return "exact_sku"
    return "similar"


def _rupees(paise):
    return "₹" + f"{paise / 100:,.2f}".removesuffix(".00")


def compare(product: dict, offers: list[dict]) -> dict:
    """Use same-style prices only, excluding sold-out listings from the recommendation."""
    valid = []
    for row in offers:
        item = _offer(row)
        if item:
            item["match"] = _match(product, item)
            valid.append(item)
    valid.sort(key=lambda o: o["price_paise"])
    best = next(
        (o for o in valid if o["match"] == "exact_sku" and o["in_stock"] is not False),
        None,
    )
    store = product.get("price_paise")
    savings = 0
    if best is None:
        message = "No available exact style-code match found. Check the label or open a store search."
    else:
        message = f"Lowest matching listing found: {best['merchant']} at {_rupees(best['price_paise'])}."
        if _money(store):
            savings = max(0, store - best["price_paise"])
            message += (
                f" Potential savings of {_rupees(savings)}."
                if savings
                else " The store price is as good or better."
            )
        message += " Check size, stock and delivery costs."
    return {"offers": valid, "best": best, "savings_paise": savings, "message": message}


def _key():
    key = os.getenv("SERPAPI_API_KEY", "").strip()
    if not key:
        raise ShoppingError("Set SERPAPI_API_KEY to enable Lens search.")
    return key


async def _request(method: str, path: str, **kwargs) -> dict:
    # Exactly one HTTP call. Provider errors may contain the key or the source URL.
    try:
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=False) as client:
            response = await client.request(
                method, "https://serpapi.com/" + path, **kwargs
            )
            response.raise_for_status()
            result = response.json()
    except (httpx.HTTPError, ValueError):
        raise ShoppingError(
            "Lens lookup unavailable. Try a store search instead."
        ) from None
    if not isinstance(result, dict) or result.get("error"):
        raise ShoppingError(
            "Lens returned no usable response. Try a store search instead."
        )
    return result


async def upload_image(image: bytes) -> str:
    """SerpApi Image API. Supply a metadata-stripped JPEG. IDs expire after 10 minutes."""
    if not isinstance(image, bytes) or not 0 < len(image) <= 500_000:
        raise ShoppingError("Use a JPEG under 500 KB for Lens search.")
    payload = await _request(
        "POST",
        "image",
        data={"api_key": _key()},
        files={"image": ("item.jpg", image, "image/jpeg")},
    )
    image_id = payload.get("image_id")
    if not isinstance(image_id, str) or not image_id.strip():
        raise ShoppingError("The retailer lookup service could not read this image.")
    return image_id


async def _visual_matches(**source) -> list[dict]:
    params = {
        "engine": "google_lens",
        "type": "visual_matches",
        "country": "in",
        "hl": "en",
        "api_key": _key(),
        **source,
    }
    result = await _request("GET", "search.json", params=params)
    matches = result.get("visual_matches", [])
    if not isinstance(matches, list):
        raise ShoppingError(
            "Lens returned no usable offers. Try a store search instead."
        )
    return [item for row in matches[:60] if (item := _offer(row))]


async def lens_uploaded(image_id: str) -> list[dict]:
    """Look up a previously uploaded image without uploading the file again."""
    if not isinstance(image_id, str) or not image_id.strip():
        raise ShoppingError("Missing Lens upload ID.")
    return await _visual_matches(image_id=image_id)


async def lens(image_url: str | bytes) -> list[dict]:
    """Prefer JPEG bytes. Only use URLs from trusted image storage."""
    if isinstance(image_url, bytes):
        return await lens_uploaded(await upload_image(image_url))
    try:
        image = urlsplit(image_url)
        if (
            image.scheme == "https"
            and image.hostname
            and not image.username
            and not image.password
        ):
            return await _visual_matches(url=image_url)
    except ValueError:
        pass
    raise ShoppingError("Lens requires an HTTPS image URL.")
