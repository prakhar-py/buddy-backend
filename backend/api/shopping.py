import asyncio
import json
import os
from typing import Literal

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    UploadFile,
)
from pydantic import BaseModel, Field

from backend import config, images, inr
from backend.api.common import Base, guard, ok
from backend.integrations import groq, shopping
from backend.storage import actions, chat, database, memory
from backend.storage import usage as ledger

router = APIRouter()


class Product(BaseModel):
    currency: Literal["INR"] = "INR"
    title: str = Field(min_length=1, max_length=240)
    brand: str = Field("", max_length=80)
    sku: str = Field("", max_length=80)
    price_paise: int = Field(
        0,
        ge=0,
        le=1_000_000_000,
        strict=True,
        description="Integer paise. For ₹6,999 use 699900. Zero means unknown.",
    )


class Comparison(Base):
    product: Product
    offers: list[dict] = Field(default_factory=list, max_length=60)


def catalogue():
    path = config.folder() / "offers.json"
    if not path.exists():
        return []
    try:
        items = json.loads(path.read_text())
        if not isinstance(items, list) or not all(isinstance(v, dict) for v in items):
            raise ValueError
        return items[:500]
    except (OSError, ValueError):
        raise HTTPException(500, "Invalid local offers.json.") from None


def report(sid, product, offers, source):
    result = shopping.compare(product, offers)
    best = result["best"]
    action = None
    if best and result["savings_paise"] > 0:
        action = actions.propose(
            sid,
            "open_offer",
            {
                "url": best["url"],
                "merchant": best["merchant"],
                **inr.price_fields(best["price_paise"]),
                "savings_paise": result["savings_paise"],
                "savings_display": result["savings_display"],
            },
        )
    if source != "lens" and best:
        result["message"] = "From the supplied listings. " + result["message"]
    price = inr.price_fields(product["price_paise"])
    if price["price_display"]:
        result["message"] = (
            f"Store price is {price['price_display']}. " + result["message"]
        )
    else:
        result["message"] = "Check the store price in rupees. " + result["message"]
    return {
        "type": "comparison",
        "currency": "INR",
        "product": {**product, **price},
        "source": source,
        "action": action,
        "search_links": shopping.search_links(product),
        "reasons": memory.shopping_context(sid),
        **result,
    }


@router.post("/shopping/compare")
def compare(x: Comparison):
    product = x.product.model_dump()
    guard(product["title"], product["brand"])
    if any(inr.foreign_money(product[k]) for k in ("title", "brand", "sku")):
        raise HTTPException(422, "Supply Indian listings and prices in rupees only.")
    result = report(
        x.session_id,
        product,
        x.offers or catalogue(),
        "provided" if x.offers else "catalogue",
    )
    chat.append(x.session_id, x.request_id, "Compare product prices", result["message"])
    return ok(result)


async def lens_step(sid, rid, op, fn):
    async def step():
        value = await fn()
        price = os.getenv("LENS_USD_PER_SEARCH")
        return value, {
            "cost_usd": 0 if op == "upload" else (float(price) if price else None)
        }

    result, _ = await ledger.tracked(sid, rid, op, "SerpApi", "google_lens", step)
    return result


@router.post("/shopping/scan")
async def scan(
    file: UploadFile = File(...),
    session_id: str = Form("main", pattern="^[a-zA-Z0-9_-]{1,80}$"),
    request_id: str = Form("", pattern="^[a-zA-Z0-9_-]{0,80}$"),
    allow_cloud: bool = Form(False),
    lens: bool = Form(False),
):
    if not allow_cloud:
        raise HTTPException(
            422, "Use only a reviewed public product crop. Set allow_cloud=true."
        )
    if not os.getenv("GROQ_API_KEY"):
        raise HTTPException(
            503, "No vision provider configured. Enter product details manually."
        )
    rid = request_id or database.uid()
    data = await asyncio.to_thread(images.jpeg, await file.read())

    # Separate ledger entries for both Lens requests. Do not hold any public media URL.
    async def lookup():
        ref = await lens_step(
            session_id, rid, "upload", lambda: shopping.upload_image(data)
        )
        return await lens_step(
            session_id, rid, "search", lambda: shopping.lens_uploaded(ref)
        )

    lens_on = lens and bool(os.getenv("SERPAPI_API_KEY"))
    vision = ledger.tracked(
        session_id,
        rid,
        "product_ocr",
        "groq",
        os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b"),
        lambda: groq.read_product(data),
    )
    results = await asyncio.gather(
        vision, *([lookup()] if lens_on else []), return_exceptions=True
    )
    if isinstance(results[0], Exception):
        raise results[0]
    product, meta = results[0]
    warnings = []
    if lens and not lens_on:
        warnings.append("Lens is not configured. No live price lookup was performed.")
    if lens_on and isinstance(results[1], Exception):
        warnings.append("Lens failed. Check prices manually.")
    use_live = lens_on and not isinstance(results[1], Exception)
    if not product["price_paise"] or (not product["title"] and not product["sku"]):
        price = inr.price_fields(product["price_paise"])
        msg = (
            f"Store price is {price['price_display']}. Crop the product name or style code."
            if price["price_display"]
            else "I couldn’t read a clear rupee price. Scan the price tag again or enter the price in rupees."
        )
        chat.append(session_id, rid, "Scan product", msg)
        return ok(
            dict(
                type="clarification",
                message=msg,
                currency="INR",
                product={**product, **price},
                action=None,
                warnings=warnings,
            ),
            request_id=rid,
            **meta,
        )
    offers = results[1] if use_live else catalogue()
    result = report(
        session_id,
        product,
        offers,
        "lens" if use_live else ("catalogue" if offers else "no_listings"),
    )
    # Persist only our own price summary, never titles, raw OCR, images or URLs.
    chat.append(session_id, rid, "Scan product", result["message"])
    result["warnings"] = warnings
    return ok(result, request_id=rid, **meta)
