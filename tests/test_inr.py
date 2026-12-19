from unittest import TestCase

from backend import inr
from backend.integrations.shopping import compare


class INRTests(TestCase):
    def test_printed_rupees(self):
        for label in (
            "6999rs",
            "Rs.6999",
            "INR 6,999",
            "₹6,999.00",
            "6999",
            "M.R.P.: ₹ 6,999/-",
            "६९९९ रुपये",
            "₹6,999*",
        ):
            with self.subTest(label=label):
                self.assertEqual(inr.parse_price(label), 699900)
        for paise, shown in (
            (699900, "₹6,999"),
            (6999, "₹69.99"),
            (12345670, "₹1,23,456.70"),
            (1000000000, "₹1,00,00,000"),
            (1, "₹0.01"),
        ):
            self.assertEqual(inr.display(paise), shown)
            self.assertEqual(inr.parse_price(shown), paise)

    def test_unusable_price(self):
        for label in (
            "",
            "₹6,999 – ₹7,999",
            "$69.99",
            "USD 69.99",
            "₹6,99",
            "6999.999",
            "6 999",
            "-499",
            "SKU-6999",
            "9e3",
            "6999 USD",
            "₹10,000,001",
        ):
            with self.subTest(label=label):
                self.assertEqual(inr.parse_price(label), 0)

    def test_conflicting_lens_amount(self):
        offer = {
            "title": "Puma",
            "url": "https://www.myntra.com/puma/test/buy",
            "price": {"value": "₹6,999", "currency": "INR", "extracted_value": 69.99},
        }
        self.assertFalse(compare({}, [offer])["offers"])
