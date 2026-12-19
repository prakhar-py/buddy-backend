import unittest
from urllib.parse import parse_qs, urlsplit

from backend.integrations.shortcuts import ActionError, make_handoff


class HandoffTest(unittest.TestCase):
    def unpack(self, handoff):
        link = urlsplit(handoff["url"])
        self.assertEqual(
            (link.scheme, link.netloc, link.path, link.fragment),
            ("shortcuts", "run-shortcut", "", ""),
        )
        query = parse_qs(link.query)
        self.assertEqual(set(query), {"name", "input", "text"})
        self.assertEqual(query["name"], [handoff["shortcut_name"]])
        self.assertEqual(query["input"], ["text"])
        self.assertEqual(len(query["text"]), 1)
        return query["text"][0]

    def test_daily_private(self):
        payload = {
            "time": "17:00",
            "timezone": "Asia/Kolkata",
            "recipient": "SensitiveName",
            "title": "SensitiveText",
            "shortcut_name": "Alternative",
        }
        h = make_handoff("daily_reminder", payload)
        self.assertEqual(h["shortcut_name"], "Buddy Daily")
        self.assertEqual(self.unpack(h), "17:00")
        self.assertNotIn("Sensitive", str(h))
        self.assertFalse("Alternative" in str(h))

    def test_rejects(self):
        for value in (None, "24:00", "3:30", "12:60", "00:00&name=Other", True):
            with self.assertRaises(ActionError):
                make_handoff("daily_reminder", {"time": value})
        with self.assertRaises(ActionError):
            make_handoff("daily_reminder", {"time": "12:00", "timezone": "UTC"})
        with self.assertRaises(ActionError):
            make_handoff("send_message", {})
        with self.assertRaises(ActionError):
            make_handoff("open_offer", None)

    def test_offer(self):
        base = "https://www.myntra.com/sports-shoes/puma/puma-shoe/12345678/buy"
        h = make_handoff(
            "open_offer",
            {
                "url": base + "?tracking=Sensitive&name=Other",
                "title": "Sensitive",
                "merchant": "Other",
            },
        )
        self.assertEqual(self.unpack(h), base)
        self.assertNotIn("Sensitive", str(h))
        self.assertEqual(h["shortcut_name"], "Buddy Offer")

    def test_reject_urls(self):
        for value in (
            None,
            "http://www.myntra.com/abc",
            "https://myntra.com.attacker.com/buy",
            "https://myntra.com@attacker.com/buy",
            "shortcuts://run-shortcut?name=Other",
            "https://www.myntra.com:8000/buy",
            "https://www.myntra.com/abc\nxyz",
        ):
            with self.subTest(url=value), self.assertRaises(ActionError):
                make_handoff("open_offer", {"url": value})


if __name__ == "__main__":
    unittest.main()
