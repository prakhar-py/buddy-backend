"""Unit tests use synthetic offers and locally mocked HTTP transport only."""

import os
import unittest
from unittest.mock import patch

import httpx

from backend.integrations.shopping import (
    ShoppingError,
    compare,
    lens,
    lens_uploaded,
    normalize_offer_url,
    search_links,
    upload_image,
)

PRODUCT = {
    "brand": "Puma",
    "title": "Running shoes",
    "sku": "310843-03",
    "price_paise": 399900,
}
ITEM = {
    "title": "Puma shoes 310843_03",
    "price_paise": 319900,
    "in_stock": True,
    "url": "https://www.myntra.com/shoes/puma/item/12345/buy",
}


class ComparisonTest(unittest.TestCase):
    def test_sort_and_match(self):
        offers = [
            ITEM,
            dict(ITEM, title="Puma shoes", price_paise=239900),
            dict(ITEM, title="Puma shoes", sku="310843-05", price_paise=249900),
            dict(ITEM, price_paise=229900, in_stock=False),
            dict(ITEM, title="Puma shoes", sku="31084303", price_paise=329900),
        ]
        result = compare(PRODUCT, offers)
        self.assertEqual(result["savings_paise"], 80000)
        self.assertEqual(result["best"]["price_paise"], 319900)
        self.assertEqual(
            [x["match"] for x in result["offers"]],
            ["exact_sku", "similar", "different_sku", "exact_sku", "exact_sku"],
        )
        self.assertEqual(offers[0], ITEM)

    def test_unconfirmed_or_missing_code(self):
        for title in (
            "Puma shoes 310843-032",
            "Puma shoes 310843-03-2",
            "Puma shoes",
            "Puma shoes 310843_04",
            "Other brand 310843-03",
        ):
            with self.subTest(title=title):
                result = compare(PRODUCT, [dict(ITEM, title=title, exact_matches=True)])
                self.assertIsNone(result["best"])
                self.assertEqual(result["savings_paise"], 0)
        for sku in ("", "PUMA", "123", "model", "310843"):
            self.assertIsNone(compare(dict(PRODUCT, sku=sku), [ITEM])["best"])

    def test_price_or_stock_uncertain(self):
        for price in (-1, 0, 1, None):
            self.assertEqual(
                compare(dict(PRODUCT, price_paise=price), [ITEM])["savings_paise"], 0
            )
        self.assertIsNone(compare(PRODUCT, [dict(ITEM, in_stock=False)])["best"])
        self.assertIsNone(
            compare(PRODUCT, [dict(ITEM, in_stock=None)])["best"]["in_stock"]
        )
        invalid = [
            None,
            0,
            {},
            dict(ITEM, currency="USD"),
            dict(ITEM, in_stock="false"),
        ]
        invalid.extend(dict(ITEM, price_paise=x) for x in ("2500", -4, True, 0, 2.6))
        self.assertEqual(compare(PRODUCT, invalid)["offers"], [])

    def test_links(self):
        valid = ITEM["url"]
        self.assertEqual(normalize_offer_url(valid + "?token=abc#fragment"), valid)
        flipkart = "https://www.flipkart.com/shoes/p/item?pid=JK52"
        self.assertEqual(normalize_offer_url(flipkart + "&other=abc"), flipkart)
        for link in (
            "//myntra.com/1",
            "https://myntra.com@evil.com/1",
            "http://myntra.com/1",
            "https://myntra.com.evil.com/1",
            "https://evil.myntra.com/1",
            "https://myntra.com/redirect?next=bad",
            "https://www.myntra.com/cart",
            "https://www.myntra.com/%2fexample.com",
            "https://www.myntra.com/hi%0ahello",
            "https://myntra.com:443/buy",
            "https://www.myntra.com/search?q=shoes",
            "shortcuts://run-shortcut?name=Other",
            "https://[invalid/",
        ):
            with self.subTest(link=link):
                self.assertIsNone(normalize_offer_url(link))
        self.assertEqual(
            compare(PRODUCT, [dict(ITEM, merchant="Bogus")])["best"]["merchant"],
            "Myntra",
        )
        self.assertEqual(
            [s["merchant"] for s in search_links(PRODUCT)], ["Myntra", "Flipkart"]
        )
        self.assertEqual(search_links({}), [])


class LensTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.calls = []
        self.responses = []
        self.key = "private-test-key"

        def handler(request):
            self.calls.append(request)
            self.assertEqual(request.url.host, "serpapi.com")
            return httpx.Response(200, json=self.responses.pop(0))

        client = httpx.AsyncClient
        self.enter_patch(patch.dict(os.environ, SERPAPI_API_KEY=self.key))
        self.enter_patch(
            patch(
                "backend.integrations.shopping.httpx.AsyncClient",
                side_effect=lambda **kw: client(
                    transport=httpx.MockTransport(handler), **kw
                ),
            )
        )

    def enter_patch(self, fixture):
        fixture.start()
        self.addCleanup(fixture.stop)

    async def test_separate_calls_and_inr(self):
        valid = {
            "title": ITEM["title"],
            "link": ITEM["url"],
            "source": "other",
            "price": {
                "value": "₹3,199.53*",
                "extracted_value": 3199.53,
                "currency": "₹",
            },
        }
        self.responses = [
            {"image_id": "sample"},
            {
                "visual_matches": [
                    valid,
                    dict(valid, price={"value": "Rs. 2,899*"}),
                    dict(valid, price={"currency": "$", "extracted_value": 40}),
                    dict(
                        valid,
                        price={
                            "currency": "INR",
                            "value": "₹5–₹900",
                            "extracted_value": 5,
                        },
                    ),
                    dict(valid, link="https://untrusted.example/sku"),
                    dict(valid, price={"extracted_value": 55}),
                    {},
                ]
            },
        ]
        image_id = await upload_image(b"image-placeholder")
        self.assertEqual(image_id, "sample")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0].url.path, "/image")
        self.assertIn(b"image-placeholder", self.calls[0].content)
        self.assertIn(self.key.encode(), self.calls[0].content)
        offers = await lens_uploaded(image_id)
        self.assertEqual(len(self.calls), 2)
        params = self.calls[1].url.params
        self.assertEqual(params["image_id"], "sample")
        self.assertEqual(params["engine"], "google_lens")
        self.assertEqual(params["type"], "visual_matches")
        self.assertEqual(params["country"], "in")
        self.assertNotIn("url", params)
        self.assertEqual([s["price_paise"] for s in offers], [319953, 289900])
        self.assertEqual(compare(PRODUCT, offers)["best"]["merchant"], "Myntra")

    async def test_url_and_bytes(self):
        self.responses = [{}, {"image_id": "sample"}, {"visual_matches": []}]
        self.assertEqual(await lens("https://assets.example/item.jpg"), [])
        self.assertEqual(
            self.calls[0].url.params["url"], "https://assets.example/item.jpg"
        )
        self.assertEqual(await lens(b"bytes"), [])
        self.assertEqual(len(self.calls), 3)

    async def test_failures(self):
        for item in ("file:///tmp/a", b"", b"X" * 500001):
            with self.assertRaises(ShoppingError):
                await lens(item)
        with patch.dict(os.environ, SERPAPI_API_KEY=""), self.assertRaises(
            ShoppingError
        ):
            await lens(b"bytes")
        self.assertFalse(self.calls)
        self.responses = [{"error": self.key}]
        with self.assertRaises(ShoppingError) as caught:
            await lens(b"bytes")
        self.assertNotIn(self.key, str(caught.exception))
        self.assertEqual(len(self.calls), 1)


if __name__ == "__main__":
    unittest.main()
