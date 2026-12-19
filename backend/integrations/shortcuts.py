"""Build fixed iOS handoffs. No device action runs on this server."""

import re
from urllib.parse import quote, urlencode, urlsplit


class ActionError(ValueError):
    """A requested action cannot be safely represented."""


def _shortcut(name: str, value: str, instructions: str, result: str) -> dict:
    query = urlencode({"name": name, "input": "text", "text": value}, quote_via=quote)
    return {
        "shortcut_name": name,
        "url": "shortcuts://run-shortcut?" + query,
        "instructions": instructions,
        "expected_result": result,
    }


def make_handoff(kind: str, payload: dict) -> dict:
    """Call after user approval. Ignore all free text, including private titles."""
    if not isinstance(payload, dict):
        raise ActionError("Expected an action payload.")
    if kind == "daily_reminder":
        at = payload.get("time")
        if not isinstance(at, str) or not re.fullmatch(
            r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", at
        ):
            raise ActionError("Use a daily time in 24-hour HH:MM format.")
        if payload.get("timezone", "Asia/Kolkata") != "Asia/Kolkata":
            raise ActionError("Confirm the reminder time in Asia/Kolkata.")
        return _shortcut(
            "Buddy Daily",
            at,
            f"Review {at} in India time. Set the daily trigger and recipient on the iPhone.",
            "Preview only. Verify the schedule in Shortcuts or Reminders.",
        )
    if kind == "open_offer":
        from backend.integrations.shopping import normalize_offer_url

        raw = payload.get("url")
        if not isinstance(raw, str) or len(raw) > 2048:
            raise ActionError("Provide a retailer listing URL.")
        try:
            url = normalize_offer_url(raw)
        except (ValueError, UnicodeError):
            url = None
        if not url:
            raise ActionError("Unsupported retailer URL.")
        return _shortcut(
            "Buddy Offer",
            url,
            f"Review the offer on {urlsplit(url).hostname}, choose your size and add it to the bag.",
            "Open the retailer listing for review. No cart change is confirmed.",
        )
    raise ActionError("Unsupported action.")
